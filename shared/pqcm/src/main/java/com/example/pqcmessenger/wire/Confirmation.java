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
        byte[][] result=chain(shared,m1,m2,m3,m4,5);
        sid=result[0]; i2r=result[1]; r2i=result[2];
    }

    public static byte[] makeM2(byte[] shared,byte[] m1,byte[] signedPrefix)throws GeneralSecurityException{
        check(signedPrefix.length==4569);
        return chain(shared,m1,Arrays.copyOf(signedPrefix,LENGTH[2]),null,null,2)[0];
    }
    public static byte[] makeM3(byte[] shared,byte[] m1,byte[] m2)throws GeneralSecurityException{
        return chain(shared,m1,m2,null,null,3)[0];
    }
    public static byte[] makeM4(byte[] shared,byte[] m1,byte[] m2,byte[] m3)throws GeneralSecurityException{
        return chain(shared,m1,m2,m3,null,4)[0];
    }
    private static byte[] prefix(int kind,byte[] id){
        return ByteBuffer.allocate(44).putInt(0x50514348).put((byte)1).put((byte)kind)
                .putShort((short)1).putInt(LENGTH[kind]-12).put(id).array();
    }
    private static byte[] tag(byte[] prk,int id,byte[] th2,byte[]... parts)throws GeneralSecurityException{
        byte[] key=derive(prk,id,th2);
        try{return mac(key,parts);}finally{Arrays.fill(key,(byte)0);}
    }
    // Construct exactly one next frame, or verify the complete chain (stage 5).
    private static byte[][] chain(byte[] shared,byte[] m1,byte[] m2,byte[] m3,byte[] m4,int stage)
            throws GeneralSecurityException{
        check(shared.length==32 && m1.length==LENGTH[1]);
        byte[] hid=Arrays.copyOfRange(m1,12,44);
        frame(m1,1,hid);frame(m2,2,hid);
        if(stage>3)frame(m3,3,hid);
        if(stage>4)frame(m4,4,hid);
        byte[] td=label("Transcript");
        byte[] th2=digest("SHA-512",td,new byte[]{2},m1,Arrays.copyOf(m2,4569));
        byte[] prk=mac(digest("SHA-256",label("ExtractSalt"),th2),shared);
        try{
            byte[] r=tag(prk,1,th2,th2);
            if(stage==2){
                System.arraycopy(r,0,m2,4569,32);
                return new byte[][]{m2};
            }
            verify(m2,r);
            byte[] th3=digest("SHA-512",td,new byte[]{3},m1,m2);
            byte[] p3=prefix(3,hid), i=tag(prk,2,th2,th3,p3);
            if(stage==3)return new byte[][]{ByteBuffer.allocate(76).put(p3).put(i).array()};
            verify(m3,i);
            byte[] th4=digest("SHA-512",td,new byte[]{4},m1,m2,m3);
            byte[] p4=prefix(4,hid), a=tag(prk,3,th2,th4,p4);
            if(stage==4)return new byte[][]{ByteBuffer.allocate(76).put(p4).put(a).array()};
            verify(m4,a);
            byte[] th5=digest("SHA-512",td,new byte[]{5},m1,m2,m3,m4);
            byte[] sid=digest("SHA-256",label("SessionID"),th5);
            byte[] root=derive(prk,4,th2);
            try{
                byte[] i2r=derive(root,5,th5);
                byte[] r2i=derive(root,6,th5);
                check(!MessageDigest.isEqual(i2r,r2i));
                return new byte[][]{sid,i2r,r2i};
            }finally{Arrays.fill(root,(byte)0);}
        }finally{Arrays.fill(prk,(byte)0);}
    }
}
