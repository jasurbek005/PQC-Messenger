package com.example.pqcmessenger.lan;

import android.app.Activity;
import android.graphics.ImageFormat;
import android.graphics.SurfaceTexture;
import android.hardware.Camera;
import android.view.TextureView;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

@SuppressWarnings("deprecation")
public final class Scanner implements TextureView.SurfaceTextureListener {
    public interface ResultHandler { void done(String text); }
    final Activity activity;
    final ResultHandler handler;
    final ExecutorService worker=Executors.newSingleThreadExecutor();
    final AtomicBoolean busy=new AtomicBoolean();
    Camera camera;
    boolean stopped;

    public Scanner(Activity activity,TextureView texture,ResultHandler handler) {
        this.activity=activity;
        this.handler=handler;
        texture.setSurfaceTextureListener(this);
        if(texture.isAvailable()) onSurfaceTextureAvailable(texture.getSurfaceTexture(),texture.getWidth(),texture.getHeight());
    }

    public void onSurfaceTextureAvailable(SurfaceTexture surface,int width,int height) {
        if(stopped || camera!=null) return;
        try {
            int id=0;
            Camera.CameraInfo info=new Camera.CameraInfo();
            for(int n=0;n<Camera.getNumberOfCameras();n++){
                Camera.getCameraInfo(n,info);
                if(info.facing==Camera.CameraInfo.CAMERA_FACING_BACK){id=n;break;}
            }
            Camera.getCameraInfo(id,info);
            camera=Camera.open(id);
            Camera.Parameters p=camera.getParameters();
            Camera.Size best=null;
            for(Camera.Size s:p.getSupportedPreviewSizes()){
                if(best==null || Math.abs(s.width-1280)<Math.abs(best.width-1280)) best=s;
            }
            final int w=best.width,h=best.height;
            p.setPreviewSize(w,h);
            p.setPreviewFormat(ImageFormat.NV21);
            if(p.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(p);
            int rotation=activity.getWindowManager().getDefaultDisplay().getRotation()*90;
            camera.setDisplayOrientation((info.orientation-rotation+360)%360);
            camera.setPreviewTexture(surface);
            camera.setPreviewCallback((bytes,cam)->{
                if(stopped || bytes==null || !busy.compareAndSet(false,true)) return;
                byte[] y=java.util.Arrays.copyOf(bytes,w*h);
                worker.execute(()->{
                    try {
                        PlanarYUVLuminanceSource src=new PlanarYUVLuminanceSource(y,w,h,0,0,w,h,false);
                        String text=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src)),
                            java.util.Collections.singletonMap(DecodeHintType.TRY_HARDER, true)).getText();
                        activity.runOnUiThread(()->{if(!stopped) handler.done(text);});
                    } catch(ReaderException | RuntimeException ignored) {
                    } finally { busy.set(false); }
                });
            });
            camera.startPreview();
        } catch(Exception e) {
            activity.getWindow().getDecorView().post(()->{ if(!stopped) handler.done(null); });
        }
    }
    public void close(){
        stopped=true;
        worker.shutdownNow();
        if(camera!=null){
            try {camera.setPreviewCallback(null); camera.stopPreview();} catch(RuntimeException ignored){}
            camera.release();
            camera=null;
        }
    }
    public boolean onSurfaceTextureDestroyed(SurfaceTexture s){ close(); return true; }
    public void onSurfaceTextureUpdated(SurfaceTexture s){}
    public void onSurfaceTextureSizeChanged(SurfaceTexture s,int w,int h){}
}
