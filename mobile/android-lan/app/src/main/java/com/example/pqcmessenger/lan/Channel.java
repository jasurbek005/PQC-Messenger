package com.example.pqcmessenger.lan;
import com.example.pqcmessenger.wire.HostPacket;


import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Arrays;
import javax.crypto.*;
import javax.crypto.spec.*;
import okio.ByteString;

final class Channel {
    private final boolean first;
    private final String room;
    private final byte[] secret, local=random();
    private SecretKey outgoing, incoming;
    private long sent, last=-1;
    private byte[] sid;
    private boolean verified;
    private boolean started;

    static byte[] random(){
        byte[] b=new byte[32];
        new SecureRandom().nextBytes(b);
        return b;
    }
    Channel(boolean first,String room,byte[] secret){
        if(secret.length!=32) throw new IllegalArgumentException();
        this.first=first;
        this.room=room;
        this.secret=secret.clone();
    }
    String hello(){
        if(started) throw new IllegalStateException();
        started=true;
        return "L3 "+(first?"A":"B")+ByteString.of(local).hex();
    }
    private static SecretKey expand(byte[] prk,String label)throws GeneralSecurityException{
        Mac mac=Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(prk,"HmacSHA256"));
        mac.update(label.getBytes(StandardCharsets.UTF_8));
        return new SecretKeySpec(mac.doFinal(new byte[]{1}),"AES");
    }
    String accept(String line)throws GeneralSecurityException{
        if(!started || outgoing!=null || !line.matches(first?"L3 B[0-9a-f]{64}":"L3 A[0-9a-f]{64}"))
            throw new GeneralSecurityException();
        byte[] remote=ByteString.decodeHex(line.substring(4)).toByteArray();
        MessageDigest hash=MessageDigest.getInstance("SHA-256");
        hash.update(("LAN3|"+room+"|").getBytes(StandardCharsets.UTF_8));
        hash.update(first?local:remote);
        byte[] salt=hash.digest(first?remote:local);
        Mac extract=Mac.getInstance("HmacSHA256");
        extract.init(new SecretKeySpec(salt,"HmacSHA256"));
        byte[] prk=extract.doFinal(secret);
        Arrays.fill(secret,(byte)0);
        try{
            sid=expand(prk,"LAN3 session").getEncoded();
            outgoing=expand(prk,first?"LAN3 A>B":"LAN3 B>A");
            incoming=expand(prk,first?"LAN3 B>A":"LAN3 A>B");
        } finally{Arrays.fill(prk,(byte)0);}
        return "L3 C"+proof(outgoing);
    }
    boolean keyed(){return incoming!=null;}
    boolean confirmed(){return verified;}
    private String proof(SecretKey key)throws GeneralSecurityException{
        // HMAC under a separately derived confirmation key.
        SecretKey confirm=expand(key.getEncoded(),"LAN3 confirmation");
        Mac mac=Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(confirm.getEncoded(),"HmacSHA256"));
        return ByteString.of(mac.doFinal(sid)).hex();
    }
    String send(String body)throws GeneralSecurityException{
        byte[] data=body.getBytes(StandardCharsets.UTF_8);
        if(!verified || data.length==0 || data.length>5400)throw new GeneralSecurityException();
        byte[] packet=HostPacket.seal(outgoing,first?1:2,sid,sent++,data);
        return "L3 D"+ByteString.of(packet).base64();
    }
    String open(String line)throws GeneralSecurityException{
        if(!keyed() || line.length()>7300)throw new GeneralSecurityException();
        if(!verified){
            if(!line.matches("L3 C[0-9a-f]{64}") || !MessageDigest.isEqual(
                    ByteString.decodeHex(proof(incoming)).toByteArray(),
                    ByteString.decodeHex(line.substring(4)).toByteArray()))throw new GeneralSecurityException();
            verified=true;
            return "";
        }
        if(!line.startsWith("L3 D"))throw new GeneralSecurityException();
        ByteString packet=ByteString.decodeBase64(line.substring(4));
        if(packet==null || !packet.base64().equals(line.substring(4)))throw new GeneralSecurityException();
        HostPacket.Opened result=HostPacket.open(incoming,first?1:2,sid,last,packet.toByteArray());
        if(result.body.length>5400)throw new GeneralSecurityException();
        last=result.counter;
        return new String(result.body,StandardCharsets.UTF_8);
    }
    void close(){Arrays.fill(secret,(byte)0);verified=false;incoming=outgoing=null;}
}
