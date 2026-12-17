package com.example.pqcmessenger.lan;
import com.example.pqcmessenger.wire.Confirmation;
import com.example.pqcmessenger.wire.HostPacket;

import java.io.*;
import java.security.GeneralSecurityException;
import java.util.Arrays;
import javax.crypto.spec.SecretKeySpec;

// Test-only pipe. No fixture keys or session export APIs are shipped in the app.
public final class Interop {
    static void check(boolean ok){if(!ok)throw new AssertionError();}
    interface Action { void run()throws Exception; }
    static void reject(Action a)throws Exception{
        try{a.run();throw new AssertionError("unexpected acceptance");}
        catch(GeneralSecurityException expected){}
    }
    static Confirmation verify(byte[][] v)throws Exception{
        return new Confirmation(v[0],v[1],v[2],v[3],v[4]);
    }
    public static void main(String[] args)throws Exception{
        DataInputStream in=new DataInputStream(System.in);
        byte[][] v=new byte[9][];
        for(int i=0;i<v.length;i++){
            int n=in.readInt();
            check(n>0 && n<=65602);
            v[i]=new byte[n];in.readFully(v[i]);
        }
        Confirmation k=verify(v);
        check(Arrays.equals(v[2], Confirmation.makeM2(v[0],v[1],Arrays.copyOf(v[2],4569))));
        check(Arrays.equals(v[3], Confirmation.makeM3(v[0],v[1],v[2])));
        check(Arrays.equals(v[4], Confirmation.makeM4(v[0],v[1],v[2],v[3])));
        for(int i=0;i<5;i++){
            for(int offset:new int[]{0,13,v[i].length-1}){
                v[i][offset]^=1;reject(()->verify(v));v[i][offset]^=1;
            }
        }
        SecretKeySpec incoming=new SecretKeySpec(k.getI2r(),"AES");
        SecretKeySpec outgoing=new SecretKeySpec(k.getR2i(),"AES");
        byte[] packet=v[5];
        HostPacket.Opened result=HostPacket.open(incoming,2,k.getSid(),-1,packet);
        check(result.counter==0 && Arrays.equals(result.body,v[6]));
        reject(()->HostPacket.open(incoming,2,k.getSid(),0,packet));
        reject(()->HostPacket.open(incoming,1,k.getSid(),-1,packet));
        for(int i=0;i<packet.length;i++){
            packet[i]^=1;reject(()->HostPacket.open(incoming,2,k.getSid(),-1,packet));packet[i]^=1;
        }
        check(Arrays.equals(packet,HostPacket.seal(incoming,1,k.getSid(),0,v[6])));
        reject(()->HostPacket.seal(outgoing,2,k.getSid(),HostPacket.LIMIT,v[7]));
        System.out.write(HostPacket.seal(outgoing,2,k.getSid(),0,v[7]));
        System.out.write(HostPacket.seal(outgoing,2,k.getSid(),2,v[8]));
        System.out.flush();
    }
}
