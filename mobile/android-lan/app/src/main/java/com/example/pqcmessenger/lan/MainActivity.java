package com.example.pqcmessenger.lan;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.EditorInfo;
import android.widget.*;
import java.util.Date;
import java.text.SimpleDateFormat;
import java.util.Locale;
import okhttp3.*;

public final class MainActivity extends Activity {
    static final int INK=0xff123b40, GREEN=0xff00786c, MINT=0xffa4f1da, PAPER=0xfff3f7f7,
        SUB=0xff4a686b, WHITE=Color.WHITE;
    LinearLayout root, messages;
    ScrollView scroll;
    EditText field;
    TextView status, send;
    Scanner scanner;
    WebSocket socket;
    int generation;
    boolean ready, first, started, viewing;
    Channel channel;
    String invite;
    ImageView qr;
    final java.util.ArrayList<String> recent=new java.util.ArrayList<>();
    static final java.util.concurrent.ExecutorService disk=java.util.concurrent.Executors.newSingleThreadExecutor();
    History history;
    void showHistory(){
        disconnect();
        viewing=true;
        page();header("Oxirgi suhbat • shu telefon",true);
        scroll=new ScrollView(this);messages=box(LinearLayout.VERTICAL,PAPER,12);
        scroll.addView(messages);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        root.addView(button("Tarixni o‘chirish",INK,WHITE,v->new android.app.AlertDialog.Builder(this)
            .setMessage("Saqlangan suhbat o‘chirilsinmi?").setNegativeButton("Bekor qilish",null)
            .setPositiveButton("O‘chirish",(d,i)->{
                disk.execute(()->{try{history.clear();}catch(Exception e){warn();}});
                home(null);
            }).show()),lp(-1,-2));
        int id=generation;
        disk.execute(()->{
            try{
                java.util.List<String> rows=history.read();
                runOnUiThread(()->{
                    if(id!=generation)return;
                    if(rows.isEmpty())status.setText("Saqlangan xabar yo‘q");
                    for(String row:rows)bubble(row.substring(6),row.startsWith("1"),row.substring(1,6));
                });
            }catch(Exception e){warn();}
        });
    }
    void warn(){runOnUiThread(()->Toast.makeText(getApplicationContext(),"Mahalliy tarix bilan ishlashda xato",Toast.LENGTH_LONG).show());}
    void record(String msg,boolean mine){
        String time=new SimpleDateFormat("HH:mm",Locale.ROOT).format(new Date());
        bubble(msg,mine,time);
        recent.add((mine?"1":"0")+time+msg);
        if(recent.size()>120)recent.remove(0);
        java.util.List<String> copy=new java.util.ArrayList<>(recent);
        disk.execute(()->{try{history.save(copy);}catch(Exception e){warn();}});
    }

    int dp(int value){return Math.round(value*getResources().getDisplayMetrics().density);}
    LinearLayout.LayoutParams lp(int w,int h){return new LinearLayout.LayoutParams(w,h);}
    LinearLayout box(int dir,int color,int padding){
        LinearLayout view=new LinearLayout(this);
        view.setOrientation(dir);
        view.setBackgroundColor(color);
        view.setPadding(dp(padding),dp(padding),dp(padding),dp(padding));
        return view;
    }
    TextView text(String value,int size,int color,boolean bold){
        TextView view=new TextView(this);
        view.setText(value); view.setTextSize(size); view.setTextColor(color);
        view.setTypeface(Typeface.create("sans-serif",bold?Typeface.BOLD:Typeface.NORMAL));
        view.setLineSpacing(dp(2),1);
        return view;
    }
    GradientDrawable round(int color,int radius){
        GradientDrawable g=new GradientDrawable();
        g.setColor(color); g.setCornerRadius(dp(radius)); return g;
    }
    TextView button(String name,int bg,int fg,View.OnClickListener action){
        TextView view=text(name,15,fg,true);
        view.setGravity(Gravity.CENTER); view.setBackground(round(bg,16));
        view.setPadding(dp(16),0,dp(16),0); view.setMinHeight(dp(50));
        view.setOnClickListener(action); view.setFocusable(true); return view;
    }
    void gap(LinearLayout parent,int height){parent.addView(new View(this),lp(1,dp(height)));}
    void page(){
        root=box(LinearLayout.VERTICAL,PAPER,0);
        setContentView(root);
    }
    void header(String subtitle,boolean exit){
        LinearLayout bar=box(LinearLayout.HORIZONTAL,INK,18);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout col=box(LinearLayout.VERTICAL,INK,0);
        col.addView(text("PQC Messenger",21,WHITE,true));
        status=text(subtitle,13,MINT,false); col.addView(status);
        bar.addView(col,new LinearLayout.LayoutParams(0,-2,1));
        if(exit) bar.addView(button("Chiqish",0xff245156,WHITE,v->home(null)));
        else bar.addView(button("LAN",0xff245156,MINT,null));
        root.addView(bar,lp(-1,-2));
    }
    void home(String error){
        disconnect();
        page(); header("LAN 3  •  Shifrlangan chat",false);
        ScrollView content=new ScrollView(this);
        LinearLayout body=box(LinearLayout.VERTICAL,PAPER,22);
        content.addView(body);
        root.addView(content,lp(-1,-1));
        gap(body,16);
        body.addView(text("Ikki telefon,\nbitta suhbat",32,INK,true));
        gap(body,12);
        body.addView(text("Ikkala telefonni kompyuter bilan bir xil Wi-Fi tarmog‘iga ulang.",16,SUB,false));
        gap(body,24);
        LinearLayout card=box(LinearLayout.VERTICAL,WHITE,18);
        card.setBackground(round(WHITE,20));
        card.addView(text("01   Kali’da serverni ishga tushiring",15,INK,true));
        gap(card,12);
        card.addView(text("02   A kompyuter kodini, B esa A telefonidagi maxfiy kodni o‘qiydi.",15,INK,true));
        gap(card,18);
        card.addView(button("A   ·   Kompyuter QR-kodi",GREEN,WHITE,v->{first=true;requestScan();}),lp(-1,-2));
        gap(card,10);
        card.addView(button("B   ·   Telefon QR-kodi",INK,WHITE,v->{first=false;requestScan();}),lp(-1,-2));
        gap(card,10);
        card.addView(button("Oxirgi suhbat",PAPER,INK,v->showHistory()),lp(-1,-2));
        body.addView(card,lp(-1,-2));
        gap(body,18);
        if(error!=null){ body.addView(text(error,15,0xffac382d,true)); gap(body,12); }
        body.addView(text("QR sinovi • PQCM v1 • PQC hali ulanmagan",14,INK,true));
        gap(body,4);
        body.addView(text("A telefonidagi kodni faqat suhbatdoshingizga ko‘rsating. Yangi suhbatning birinchi xabari eski tarixni almashtiradi. Oxirgi 120 xabar shifrlab saqlanadi.",14,SUB,false));
    }
    void requestScan(){
        if(checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{Manifest.permission.CAMERA},1);
        }else scan();
    }
    @Override public void onRequestPermissionsResult(int request,String[] names,int[] result){
        super.onRequestPermissionsResult(request,names,result);
        if(request==1 && result.length>0 && result[0]==PackageManager.PERMISSION_GRANTED) scan();
        else home("QR uchun kamera ruxsati kerak. Telefon sozlamalaridan ruxsat bering.");
    }
    void scan(){
        page(); header("Kamera",true);
        TextureView preview=new TextureView(this);
        root.addView(preview,new LinearLayout.LayoutParams(-1,0,1));
        TextView hint=text("QR-kod to‘liq ko‘rinsin. A uchun kompyuter, B uchun telefon.",15,INK,true);
        hint.setPadding(dp(20),dp(18),dp(20),dp(18)); root.addView(hint);
        scanner=new Scanner(this,preview,code->{
            stopCamera();
            if(code==null) home("Kamerani ochib bo‘lmadi.");
            else try{
                String room;
                byte[] secret;
                if(first){
                    room=code;
                    if(!room.startsWith("PQCL3|"))throw new IllegalArgumentException();
                    secret=Channel.random();
                    invite="JOIN3:"+okio.ByteString.of(secret).hex()+":"+room;
                }else{
                    if(!code.matches("JOIN3:[0-9a-f]{64}:PQCL3[|].+"))throw new IllegalArgumentException();
                    secret=okio.ByteString.decodeHex(code.substring(6,70)).toByteArray();
                    room=code.substring(71);
                }
                channel=new Channel(first,room,secret);
                java.util.Arrays.fill(secret,(byte)0);
                connect(room);
            }catch(Exception e){home("Kod mos kelmadi. A kompyuter kodini, B telefon kodini o‘qiydi.");}
        });
    }
    void connect(String code){
        page(); header("Ulanmoqda…",true);
        TextView note=text("LAN 3  •  AES-256-GCM  •  Sinov",12,SUB,false);
        note.setGravity(Gravity.CENTER); root.addView(note,lp(-1,dp(36)));
        scroll=new ScrollView(this); messages=box(LinearLayout.VERTICAL,PAPER,12);
        scroll.addView(messages); root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout bottom=box(LinearLayout.HORIZONTAL,WHITE,10);
        bottom.setGravity(Gravity.CENTER_VERTICAL);
        field=new EditText(this); field.setTextSize(16); field.setTextColor(INK);
        field.setHintTextColor(SUB); field.setBackground(round(PAPER,16));
        field.setPadding(dp(14),dp(12),dp(14),dp(12));
        field.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        field.setSaveEnabled(false);field.setSingleLine(true); field.setImeOptions(EditorInfo.IME_ACTION_SEND);
        field.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(1800)});
        field.setOnEditorActionListener((v,id,e)->{if(id==EditorInfo.IME_ACTION_SEND){submit();return true;}return false;});
        LinearLayout.LayoutParams f=new LinearLayout.LayoutParams(0,-2,1); f.rightMargin=dp(8);
        bottom.addView(field,f);
        send=button("Yuborish",GREEN,WHITE,v->submit()); bottom.addView(send);
        root.addView(bottom,lp(-1,-2)); state(false,"Ulanmoqda…");
        final int epoch=++generation;
        try{
            socket=Relay.connect(code,new WebSocketListener(){
                void ui(Runnable r){runOnUiThread(()->{if(epoch==generation)r.run();});}
                @Override public void onMessage(WebSocket s,String line){
                    ui(()->{
                        try{receive(line);}catch(Exception e){home("Sessiya tekshiruvi o‘tmadi. Yangidan ulaning.");}
                    });
                }
                @Override public void onClosing(WebSocket s,int c,String reason){s.close(1000,null);ui(()->home("Server ulanishni yopdi."));}
                @Override public void onFailure(WebSocket s,Throwable t,Response response){
                    ui(()->home(response!=null && response.code()==409 ? "Xona band. Ikki telefon ulangan." :
                        "Ulanib bo‘lmadi. Wi-Fi va serverni tekshiring, so‘ng yangi kodni skanerlang."));
                }
            });
        }catch(Exception e){home("QR-kod mos kelmadi. Kali’dagi kodni skanerlang.");}
    }
    void receive(String line)throws Exception{
        if(line.equals("WAIT")){
            if(started){home("Suhbatdosh uzildi. Yangi kod bilan ulaning.");return;}
            state(false,first?"B telefonida shu kodni o‘qing":"A telefoni kutilmoqda");
            if(first && qr==null){
                com.google.zxing.common.BitMatrix bits=new com.google.zxing.qrcode.QRCodeWriter()
                    .encode(invite,com.google.zxing.BarcodeFormat.QR_CODE,720,720);
                Bitmap bmp=Bitmap.createBitmap(720,720,Bitmap.Config.ARGB_8888);
                int[] pixels=new int[720*720];
                for(int i=0;i<pixels.length;i++)pixels[i]=bits.get(i%720,i/720)?Color.BLACK:WHITE;
                bmp.setPixels(pixels,0,720,0,0,720,720);
                qr=new ImageView(this);qr.setImageBitmap(bmp);
                qr.setAdjustViewBounds(true);
                messages.addView(qr,lp(-1,-2));
                messages.addView(text("Maxfiy kod. Faqat B telefoniga ko‘rsating.",15,INK,true));
            }
        }else if(line.equals("READY")&&!started){
            started=true;invite=null;qr=null;messages.removeAllViews();
            state(false,"Kalit tekshirilmoqda…");
            if(!socket.send(channel.hello()))throw new IllegalStateException();
        }else if(!channel.keyed()){
            if(!socket.send(channel.accept(line)))throw new IllegalStateException();
        }else{
            String msg=channel.open(line);
            if(msg.isEmpty())state(true,"●  Shifrlangan suhbat");
            else record(msg,false);
        }
    }
    void state(boolean active,String label){
        ready=active; status.setText(label); send.setEnabled(active); send.setAlpha(active?1f:0.4f);
        field.setEnabled(active); field.setHint(active?"Xabar yozing…":"Kutilmoqda…");
    }
    void submit(){
        String body=field.getText().toString().trim();
        if(!ready||body.isEmpty()||socket==null)return;
        try{
            if(!socket.send(channel.send(body)))throw new IllegalStateException();
            field.setText("");record(body,true);
        }catch(Exception e){home("Xabar yuborilmadi. Qayta ulaning.");}
    }
    void bubble(String body,boolean mine,String time){
        LinearLayout cell=box(LinearLayout.VERTICAL,WHITE,12);
        cell.setBackground(round(mine?GREEN:WHITE,17));
        TextView msg=text(body,16,mine?WHITE:INK,false);
        msg.setMaxWidth((int)(getResources().getDisplayMetrics().widthPixels*.69f));
        msg.setTextIsSelectable(true);
        cell.addView(msg);
        TextView stamp=text((mine?"Siz":"Suhbatdosh")+"  ·  "+time,11,mine?0xffd0fff1:SUB,false);
        cell.addView(stamp);
        LinearLayout.LayoutParams p=lp(-2,-2); p.gravity=mine?Gravity.END:Gravity.START;p.bottomMargin=dp(9);
        if(messages.getChildCount()>=120)messages.removeViewAt(0);
        messages.addView(cell,p);
        ScrollView target=scroll; target.post(()->target.fullScroll(View.FOCUS_DOWN));
    }
    void stopCamera(){if(scanner!=null){scanner.close();scanner=null;}}
    void disconnect(){
        generation++;ready=false;started=false;viewing=false;recent.clear();invite=null;qr=null;
        if(channel!=null){channel.close();channel=null;}stopCamera();
        if(socket!=null){socket.close(1000,null);socket=null;}
        messages=null;field=null;send=null;scroll=null;
    }
    @Override public void onCreate(Bundle b){super.onCreate(b);getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);history=new History(getApplicationContext());home(null);}
    @Override public void onBackPressed(){if(viewing||scanner!=null||socket!=null)home(null);else super.onBackPressed();}
    @Override protected void onPause(){if(scanner!=null)home(null);super.onPause();}
    @Override protected void onDestroy(){disconnect();super.onDestroy();}
}
