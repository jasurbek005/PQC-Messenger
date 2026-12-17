package com.example.pqcmessenger.wire;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** integrated_message_v1.py wire format. The caller owns counter reservation. */
public final class HostPacket {
    private HostPacket() {}
    public static final int HEADER=50, MAX=65536, LIMIT=1<<24;
    private static final int MAGIC=0x5051434d;
    private static final byte[] DOMAIN="PQC-Messenger/host-message/v1\0".getBytes(StandardCharsets.US_ASCII);

    public static final class Opened {
        public final long counter;
        public final byte[] body;
        Opened(long n,byte[] data){counter=n;body=data;}
    }
    private static void require(boolean ok)throws GeneralSecurityException{
        if(!ok) throw new GeneralSecurityException("Message rejected");
    }
    private static boolean keySizeOk(SecretKey key) {
        if (!(key instanceof javax.crypto.spec.SecretKeySpec) || !"AES".equalsIgnoreCase(key.getAlgorithm())) return false;
        byte[] raw = key.getEncoded();
        if (raw == null) return false;
        try { return raw.length == 32; }
        finally { Arrays.fill(raw, (byte)0); }
    }
    private static Cipher init(int op,SecretKey key,int sender,long n,byte[] header)
            throws GeneralSecurityException {
        require((sender==1||sender==2) && n>=0 && n<LIMIT);
        byte[] iv=ByteBuffer.allocate(12).putInt(sender).putLong(n).array();
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(op,key,new GCMParameterSpec(128,iv));
        cipher.updateAAD(DOMAIN);
        cipher.updateAAD(header,0,HEADER);
        return cipher;
    }
    public static byte[] seal(SecretKey key,int sender,byte[] sid,long n,byte[] data)
            throws GeneralSecurityException {
        require(keySizeOk(key) && sid.length==32 && data.length>0 && data.length<=MAX);
        ByteBuffer packet=ByteBuffer.allocate(HEADER+data.length+16);
        packet.putInt(MAGIC).put((byte)1).put((byte)sender).put(sid).putLong(n).putInt(data.length);
        packet.put(init(Cipher.ENCRYPT_MODE,key,sender,n,packet.array()).doFinal(data));
        return packet.array();
    }
    public static Opened open(SecretKey key,int receiver,byte[] sid,long last,byte[] packet)
            throws GeneralSecurityException {
        require(keySizeOk(key) && packet.length>=HEADER+17 && packet.length<=HEADER+16+MAX && last>=-1);
        packet=packet.clone();
        ByteBuffer input=ByteBuffer.wrap(packet);
        require(input.getInt()==MAGIC && input.get()==1);
        int sender=input.get();
        byte[] actual=new byte[32];
        input.get(actual);
        long n=input.getLong();
        require(sender==3-receiver && Arrays.equals(actual,sid) && n>last
                && input.getInt()==packet.length-HEADER-16);
        byte[] body=init(Cipher.DECRYPT_MODE,key,sender,n,packet)
                .doFinal(packet,HEADER,packet.length-HEADER);
        return new Opened(n,body);
    }
}
