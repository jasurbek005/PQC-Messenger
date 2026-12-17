package com.example.pqcmessenger.lan;

import android.content.Context;
import android.security.keystore.*;
import android.util.AtomicFile;
import java.io.*;
import java.security.KeyStore;
import java.util.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

final class History {
    private static final String NAME="lan2-history";
    private final AtomicFile file;
    History(Context context){file=new AtomicFile(new File(context.getNoBackupFilesDir(),NAME));}
    private SecretKey key(boolean create)throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if(ks.containsAlias(NAME))return (SecretKey)ks.getKey(NAME,null);
        if(!create)throw new IOException();
        KeyGenerator g=KeyGenerator.getInstance("AES","AndroidKeyStore");
        g.init(new KeyGenParameterSpec.Builder(NAME,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return g.generateKey();
    }
    void save(List<String> entries)throws Exception{
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream data=new DataOutputStream(bytes);
        for(String s:entries)data.writeUTF(s);
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE,key(true));
        byte[] result=c.doFinal(bytes.toByteArray());
        if(c.getIV().length!=12)throw new IOException();
        FileOutputStream out=file.startWrite();
        try{out.write(c.getIV());out.write(result);file.finishWrite(out);}
        catch(Exception e){file.failWrite(out);throw e;}
    }
    List<String> read()throws Exception{
        List<String> list=new ArrayList<>();
        byte[] raw;
        try{raw=file.readFully();}catch(FileNotFoundException e){return list;}
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key(false),new GCMParameterSpec(128,raw,0,12));
        DataInputStream data=new DataInputStream(new ByteArrayInputStream(c.doFinal(raw,12,raw.length-12)));
        while(data.available()>0)list.add(data.readUTF());
        return list;
    }
    void clear()throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        ks.deleteEntry(NAME);
        file.delete();
    }
}
