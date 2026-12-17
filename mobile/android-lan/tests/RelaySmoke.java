package com.example.pqcmessenger.lan;

import okhttp3.*;
import java.util.concurrent.*;
import com.google.zxing.*;
import com.google.zxing.qrcode.QRCodeReader;
import com.google.zxing.common.HybridBinarizer;
import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;

public final class RelaySmoke extends WebSocketListener {
    final BlockingQueue<String> q = new LinkedBlockingQueue<>();
    public void onMessage(WebSocket ws,String msg){q.add(msg);}
    public void onFailure(WebSocket ws,Throwable err,Response resp){
        q.add(resp==null?err.getClass().getSimpleName():"HTTP "+resp.code());
    }
    void expect(String value) throws Exception {
        String got=q.poll(10,TimeUnit.SECONDS);
        if(!value.equals(got))throw new AssertionError(value+" vs "+got);
    }
    static void reject(Channel receiver,String packet)throws Exception{
        try{receiver.open(packet);throw new AssertionError("Unexpected acceptance");}
        catch(java.security.GeneralSecurityException expected){}
    }
    static void check(boolean ok){if(!ok)throw new AssertionError();}
    public static void main(String[] args) throws Exception {
        BufferedImage image=ImageIO.read(new java.io.File(args[0]));
        int w=image.getWidth(), h=image.getHeight();
        int[] pixels=image.getRGB(0,0,w,h,null,0,w);
        String code=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(
                new RGBLuminanceSource(w,h,pixels))),
                java.util.Collections.singletonMap(DecodeHintType.PURE_BARCODE, Boolean.TRUE)).getText();
        RelaySmoke a=new RelaySmoke(), b=new RelaySmoke(), extra=new RelaySmoke(), bad=new RelaySmoke();
        String[] p=code.split("\\|");
        p[3]="ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff";
        Relay.connect(String.join("|",p),bad);
        bad.expect("SSLHandshakeException");
        Relay.connect(code.substring(0,code.length()-1)+(code.endsWith("a")?"b":"a"),extra);
        extra.expect("HTTP 401");
        WebSocket one=Relay.connect(code,a);a.expect("WAIT");
        WebSocket two=Relay.connect(code,b);a.expect("READY");b.expect("READY");
        Relay.connect(code,extra);extra.expect("HTTP 409");
        byte[] secret=Channel.random();
        Channel x=new Channel(true,code,secret),y=new Channel(false,code,secret);
        String ax=x.hello(),by=y.hello();
        one.send(ax);two.send(by);a.expect(by);b.expect(ax);
        String proofX=x.accept(by),proofY=y.accept(ax);
        one.send(proofX);two.send(proofY);a.expect(proofY);b.expect(proofX);
        check(x.open(proofY).isEmpty()&&y.open(proofX).isEmpty());
        String packet=x.send("Salom 🔐");
        check(!packet.contains("Salom"));
        one.send(packet);b.expect(packet);
        reject(x,packet);
        reject(y,"L3 D"+(packet.charAt(4)=='A'?"B":"A")+packet.substring(5));
        check(y.open(packet).equals("Salom 🔐"));
        reject(y,packet);
        String reply=y.send("Javob!");
        two.send(reply);a.expect(reply);check(x.open(reply).equals("Javob!"));
        Channel f=new Channel(true,code,secret),g=new Channel(false,code,Channel.random());
        String fh=f.hello(),gh=g.hello();
        String fp=f.accept(gh),gp=g.accept(fh);
        reject(f,gp);reject(g,fp);
        Channel u=new Channel(true,code,secret),v=new Channel(false,code,secret);
        String uh=u.hello(),vh=v.hello();
        String up=u.accept(vh),vp=v.accept(uh);
        reject(v,proofX);v.open(up);u.open(vp);reject(v,packet);
        String big=String.join("",java.util.Collections.nCopies(1800,"界"));
        String encrypted=u.send(big);one.send(encrypted);b.expect(encrypted);
        check(v.open(encrypted).equals(big));
        System.out.println("Key confirmation, wrong key, reflection, tampering, replay, new session, max length PASS");
        two.close(1000,null);a.expect("WAIT");
        one.close(1000,null);
        System.out.println("QR + pin rejection + token rejection + two clients + third refusal + UTF-8 + disconnect PASS");
        System.exit(0);
    }
}
