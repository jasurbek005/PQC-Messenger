package com.example.pqcmessenger.lan;

import java.security.*;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.concurrent.TimeUnit;
import javax.net.ssl.*;
import okhttp3.*;

public final class Relay {
    static boolean isLan(String host) {
        if(host.equals("127.0.0.1")) return true; // adb reverse for USB demos
        String[] parts=host.split("\\.",-1);
        if(parts.length!=4) return false;
        for(String p:parts) if(!p.matches("0|[1-9][0-9]{0,2}") || Integer.parseInt(p)>255) return false;
        int b=Integer.parseInt(parts[1]);
        return parts[0].equals("10") || (parts[0].equals("192") && b==168) ||
               (parts[0].equals("172") && b>=16 && b<=31);
    }

    static WebSocket connect(String code,WebSocketListener listener) throws GeneralSecurityException {
        return open(code,listener,"PQCL3","/chat");
    }

    public static WebSocket connectPqch(String code,WebSocketListener listener) throws GeneralSecurityException {
        if(code.startsWith("PQCN1|")) return InternetRelay.connect(code, listener);
        return open(code,listener,"PQCH1","/pqch");
    }

    private static WebSocket open(String code,WebSocketListener listener,String format,String path)
            throws GeneralSecurityException {
        if(code.length()>160) throw new IllegalArgumentException();
        String[] f=code.trim().split("\\|",-1);
        if(f.length!=5 || !f[0].equals(format) || !isLan(f[1]) ||
           !f[2].matches("[1-9][0-9]{3,4}") || !f[3].matches("[0-9a-f]{64}") ||
           !f[4].matches("[0-9a-f]{32}")) throw new IllegalArgumentException();
        int port=Integer.parseInt(f[2]);
        if(port<1024 || port>65535) throw new IllegalArgumentException();
        byte[] pin=new byte[32];
        for(int i=0;i<32;i++) pin[i]=(byte)Integer.parseInt(f[3].substring(i*2,i*2+2),16);
        X509TrustManager tm=new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
            public void checkClientTrusted(X509Certificate[] c,String a)throws CertificateException {
                throw new CertificateException();
            }
            public void checkServerTrusted(X509Certificate[] chain,String auth)throws CertificateException {
                if(chain==null||chain.length==0) throw new CertificateException();
                try {
                    byte[] hash=MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
                    if(!MessageDigest.isEqual(hash,pin)) throw new CertificateException("Pin mismatch");
                    chain[0].checkValidity();
                } catch(NoSuchAlgorithmException e){throw new CertificateException(e);}
            }
        };
        SSLContext tls=SSLContext.getInstance("TLS");
        tls.init(null,new TrustManager[]{tm},new SecureRandom());
        OkHttpClient client=new OkHttpClient.Builder().sslSocketFactory(tls.getSocketFactory(),tm)
            .proxy(java.net.Proxy.NO_PROXY).followRedirects(false).followSslRedirects(false)
            .connectTimeout(8,TimeUnit.SECONDS).pingInterval(15,TimeUnit.SECONDS)
            .retryOnConnectionFailure(false).build();
        Request request=new Request.Builder().url("wss://"+f[1]+":"+port+path)
            .header("Authorization","Bearer "+f[4]).build();
        return client.newWebSocket(request,listener);
    }
}
