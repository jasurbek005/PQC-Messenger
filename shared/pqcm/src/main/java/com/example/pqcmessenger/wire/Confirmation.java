package com.example.pqcmessenger.wire;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Arrays;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * Pure confirmation layer from integrated_crypto_v1.py.
 * Caller must separately validate identities, signatures and KEM, and authorize installation.
 * Never interpret a successful MAC check alone as session authorization.
 */
public final class Confirmation implements AutoCloseable {
    private static final int[] LENGTH={0,8601,4601,76,76};
    private static byte[] label(String name){
        return ("PQC-Messenger-HS-v1-"+name).getBytes(StandardCharsets.US_ASCII);
    }
    private static byte[] digest(String algorithm,byte[]... parts)throws GeneralSecurityException{
        MessageDigest d=MessageDigest.getInstance(algorithm);
        for(byte[] part:parts)d.update(part);
        return d.digest();
    }
    private static byte[] mac(byte[] key,byte[]... parts)throws GeneralSecurityException{
        Mac m=Mac.getInstance("HmacSHA256");
        m.init(new SecretKeySpec(key,"HmacSHA256"));
        for(byte[] part:parts)m.update(part);
        return m.doFinal();
    }
    private static byte[] derive(byte[] key,int id,byte[] th)throws GeneralSecurityException{
        return mac(key,label("KDF"),new byte[]{(byte)id,0,32},th,new byte[]{1});
    }
    private static void check(boolean ok)throws GeneralSecurityException{
        if(!ok)throw new GeneralSecurityException("Rejected handshake");
    }
    private static void frame(byte[] msg,int kind,byte[] hid)throws GeneralSecurityException{
        check(msg.length==LENGTH[kind]);
        ByteBuffer input=ByteBuffer.wrap(msg);
        check(input.getInt()==0x50514348 && input.get()==1 && input.get()==kind
                && input.getShort()==1 && input.getInt()==msg.length-12);
        check(Arrays.equals(hid,Arrays.copyOfRange(msg,12,44)));
    }
    private static void verify(byte[] frame,byte[] expected)throws GeneralSecurityException{
        check(MessageDigest.isEqual(expected,Arrays.copyOfRange(frame,frame.length-32,frame.length)));
    }
    private final byte[] sid,i2r,r2i;
    private boolean closed;
    public byte[] getSid(){return sid.clone();}
    public synchronized byte[] getI2r(){if(closed)throw new IllegalStateException();return i2r.clone();}
    public synchronized byte[] getR2i(){if(closed)throw new IllegalStateException();return r2i.clone();}
    @Override public synchronized void close(){
        closed=true; Arrays.fill(i2r,(byte)0); Arrays.fill(r2i,(byte)0);
    }
    public Confirmation(byte[] shared,byte[] m1,byte[] m2,byte[] m3,byte[] m4)throws GeneralSecurityException{
        check(shared.length==32 && m1.length==LENGTH[1]);
        byte[] hid=Arrays.copyOfRange(m1,12,44);
        frame(m1,1,hid);frame(m2,2,hid);frame(m3,3,hid);frame(m4,4,hid);
        byte[] td=label("Transcript");
        byte[] th2=digest("SHA-512",td,new byte[]{2},m1,Arrays.copyOf(m2,4569));
        byte[] prk=mac(digest("SHA-256",label("ExtractSalt"),th2),shared);
        try{
            verify(m2,mac(derive(prk,1,th2),th2));
            byte[] th3=digest("SHA-512",td,new byte[]{3},m1,m2);
            verify(m3,mac(derive(prk,2,th2),th3,Arrays.copyOf(m3,44)));
            byte[] th4=digest("SHA-512",td,new byte[]{4},m1,m2,m3);
            verify(m4,mac(derive(prk,3,th2),th4,Arrays.copyOf(m4,44)));
            byte[] th5=digest("SHA-512",td,new byte[]{5},m1,m2,m3,m4);
            sid=digest("SHA-256",label("SessionID"),th5);
            byte[] root=derive(prk,4,th2);
            try{
                i2r=derive(root,5,th5);
                r2i=derive(root,6,th5);
                check(!MessageDigest.isEqual(i2r,r2i));
            }finally{Arrays.fill(root,(byte)0);}
        }finally{Arrays.fill(prk,(byte)0);}
    }
}
