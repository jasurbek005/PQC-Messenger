package com.example.pqcmessenger.lan;

import java.net.InetAddress;
import java.net.Proxy;
import java.net.UnknownHostException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import okhttp3.*;

/** Internet invites carry a DNS name and a single seat credential. No user-supplied URL. */
public final class InternetRelay {
    private InternetRelay() {}

    private static String[] parse(String code) {
        if (code.length() > 200) throw new IllegalArgumentException();
        String[] f = code.split("\\|", -1);
        if (f.length != 3 || !"PQCN1".equals(f[0]) || f[1].length() > 128 ||
            !f[1].matches("([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}") ||
            !f[2].matches("[0-9a-f]{64}")) throw new IllegalArgumentException();
        return f;
    }

    public static String host(String code) { return parse(code)[1]; }

    private static List<InetAddress> resolve(String name) throws UnknownHostException {
        List<InetAddress> result = new ArrayList<>();
        for (InetAddress ip : Dns.SYSTEM.lookup(name)) {
            byte[] b = ip.getAddress();
            int a = b[0] & 255, s = b[1] & 255;
            if (ip.isAnyLocalAddress() || ip.isLoopbackAddress() || ip.isLinkLocalAddress()
                || ip.isSiteLocalAddress() || ip.isMulticastAddress()) continue;
            if (b.length == 16 && (a & 224) != 32) continue;
            if (b.length == 4 && (a == 0 || a >= 224 || (a == 100 && s >= 64 && s <= 127)
                || (a == 198 && (s == 18 || s == 19)))) continue;
            result.add(ip);
        }
        if (result.isEmpty()) throw new UnknownHostException("No public address");
        return result;
    }

    static WebSocket connect(String code, WebSocketListener listener) {
        return open(code, listener, "/pqch");
    }

    public static WebSocket mail(String code, WebSocketListener listener) {
        return open(code, listener, "/mail");
    }

    public static WebSocket pairing(String code, WebSocketListener listener) {
        return open(code, listener, "/lookup");
    }

    private static WebSocket open(String code, WebSocketListener listener, String path) {
        String[] f = parse(code);
        OkHttpClient client = new OkHttpClient.Builder()
            .proxy(Proxy.NO_PROXY).dns(InternetRelay::resolve)
            .followRedirects(false).followSslRedirects(false)
            .retryOnConnectionFailure(false).connectTimeout(15, TimeUnit.SECONDS)
            .pingInterval(20, TimeUnit.SECONDS).build();
        String prefix = f[1].matches("[a-z0-9]{20}\\.supabase\\.co")
            ? "/functions/v1/pqc-relay" : "";
        Request request = new Request.Builder().url("wss://" + f[1] + prefix + path)
            .header("Authorization", "Bearer " + f[2]).build();
        return client.newWebSocket(request, listener);
    }
}
