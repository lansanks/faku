package local.fitdeck;

import android.Manifest;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.SoundPool;
import android.view.HapticFeedbackConstants;
import android.content.res.AssetFileDescriptor;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.pm.PackageManager;
import android.os.*;
import android.webkit.*;
import android.widget.ArrayAdapter;
import java.util.*;
import java.io.IOException;
import java.io.File;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final UUID SERVICE = UUID.fromString("af619001-fb80-42d2-b745-0ee457aa0410");
    private static final UUID EVENT = UUID.fromString("af619002-fb80-42d2-b745-0ee457aa0410");
    private static final UUID MOTOR = UUID.fromString("af619003-fb80-42d2-b745-0ee457aa0410");
    private static final UUID PAIR_CHECK = UUID.fromString("af619004-fb80-42d2-b745-0ee457aa0410");
    private boolean checkingPair;
    private BluetoothGattCharacteristic motor;
    private byte[] session;
    private boolean foreground, stopping;
    private final java.security.SecureRandom random=new java.security.SecureRandom();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ArrayDeque<byte[]> queue = new ArrayDeque<>();
    private BluetoothAdapter adapter;
    private BluetoothGatt gatt;
    private BluetoothGattCharacteristic event;
    private ScanCallback scanning;
    private BluetoothLeScanner scanner;
    private AlertDialog picker;
    private WebView web;
    private Runnable timeout;
    private FrameLayout intro;
    private boolean pageReady, logoReady, fading;
    private File introMarker;

    private void attachContent() {
        introMarker = new File(getCacheDir(), "pinx-intro-seen");
        if (introMarker.exists()) { setContentView(web); return; }
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xff000000);
        root.addView(web);
        intro = new FrameLayout(this);
        intro.setBackgroundColor(0xff000000);
        intro.setClickable(true);
        root.addView(intro);
        float dp = getResources().getDisplayMetrics().density;
        int size = Math.round(100 * dp);
        ImageView mark = new ImageView(this);
        mark.setImageResource(getResources().getIdentifier("pinx_icon", "drawable", getPackageName()));
        mark.setScaleType(ImageView.ScaleType.CENTER_CROP);
        GradientDrawable tile = new GradientDrawable();
        tile.setColor(0xfffd5800);
        tile.setCornerRadius(23 * dp);
        mark.setBackground(tile);
        mark.setClipToOutline(true);
        mark.setAlpha(0f);
        mark.setScaleX(.88f); mark.setScaleY(.88f);
        intro.addView(mark, new FrameLayout.LayoutParams(size, size, Gravity.CENTER));
        setContentView(root);
        mark.post(() -> {
            if (dead || intro == null) return;
            mark.animate().alpha(1f).scaleX(1f).scaleY(1f).setStartDelay(110).setDuration(420).start();
            ui.postDelayed(() -> { logoReady = true; revealHome(); }, 870);
            ui.postDelayed(() -> { if (!dead && intro != null) fadeIntro(); }, 4000);
        });
    }

    private void revealHome() {
        if (pageReady && logoReady) fadeIntro();
    }

    private void fadeIntro() {
        if (dead || intro == null || fading) return;
        fading = true;
        intro.animate().alpha(0f).setDuration(240).withEndAction(() -> {
            if (dead || intro == null) return;
            ((FrameLayout)intro.getParent()).removeView(intro);
            intro = null;
            if (pageReady) {
                try { introMarker.createNewFile(); } catch (IOException ignored) { }
            }
        }).start();
    }
    private SoundPool sounds;
    private int detent, swipe;
    private int loadSound(String file) {
        try (AssetFileDescriptor fd = getAssets().openFd(file)) {
            return sounds.load(fd, 1);
        } catch (IOException ignored) { return 0; }
    }
    private void feedback(boolean tick) {
        if (dead || !web.hasWindowFocus() || (tick && event == null)) return;
        if (tick) web.performHapticFeedback(Build.VERSION.SDK_INT >= 34
                ? HapticFeedbackConstants.SEGMENT_FREQUENT_TICK : HapticFeedbackConstants.CLOCK_TICK);
        AudioManager audio = (AudioManager)getSystemService(AUDIO_SERVICE);
        if (audio == null || audio.getRingerMode() != AudioManager.RINGER_MODE_NORMAL) return;
        float level = tick ? .11f : .09f;
        sounds.play(tick ? detent : swipe, level, level, 1, 0, 1f);
    }
    private boolean writing, dead;
    private int sequence;
    private String status = "未连接板子", detail = "可离线浏览训练卡", action = "连接板子";

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        BluetoothManager manager = (BluetoothManager)getSystemService(BLUETOOTH_SERVICE);
        adapter = manager == null ? null : manager.getAdapter();
        sounds = new SoundPool.Builder().setMaxStreams(1).setAudioAttributes(
                new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()).build();
        detent = loadSound("detent.wav");
        swipe = loadSound("swipe.wav");
        web = new WebView(this);
        web.setBackgroundColor(0xff000000);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, String url) { return true; }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest req) {
                Uri u=req.getUrl(); String path=u.getPath();
                if ("https".equals(u.getScheme()) && "pinx.invalid".equals(u.getHost()) &&
                        path!=null && path.matches("/(?:brand/)?[a-zA-Z0-9_-]+\\.(?:html|css|js|png|svg)")) {
                    String type=path.endsWith(".js")?"text/javascript":path.endsWith(".css")?"text/css":
                            path.endsWith(".svg")?"image/svg+xml":path.endsWith(".png")?"image/png":"text/html";
                    try { return new WebResourceResponse(type, "UTF-8", getAssets().open(path.substring(1))); }
                    catch(IOException ignored) {}
                }
                return new WebResourceResponse("text/plain","UTF-8",404,"Not Found",Collections.emptyMap(),null);
            }
            @Override public void onPageFinished(WebView v, String url) { render(); pageReady=true; revealHome(); }
        });
        web.addJavascriptInterface(new Bridge(), "Deck");
        attachContent();
        web.loadUrl("https://pinx.invalid/index.html");
    }

    public final class Bridge {
        @JavascriptInterface public void feedback(boolean tick) {
            ui.post(() -> MainActivity.this.feedback(tick));
        }
        @JavascriptInterface public void preset(int tenths) { ui.post(() -> {
            if(dead || gatt==null || event==null || session!=null || checkingPair ||
                    tenths<0 || tenths>50 || queue.size()>=64) {
                if(!dead) web.evaluateJavascript("window.presetRejected?.()",null);
                return;
            }
            queue.add(new byte[]{3,3,(byte)tenths,0,(byte)++sequence});
            if(!writing) send();
        }); }
        @JavascriptInterface public void motor(int op,int value) { ui.post(()->{
            if(dead) return;
            if(op==3) { stopMotor(); return; }
            if(!foreground || value<0 || value>65) return;
            if(op==1) {
                if(session!=null) return;
                if(motor==null || writing || gatt==null) { motorState("idle","板端未开放调试或正在通信，请查看 SSH 终端后重试"); return; }
                if(checkingPair) { motorState("idle","正在配对，请查看手机系统提示"); return; }
                if(gatt.getDevice().getBondState()!=BluetoothDevice.BOND_BONDED) {
                    BluetoothGattCharacteristic check=gatt.getService(SERVICE).getCharacteristic(PAIR_CHECK);
                    if(check==null || !gatt.readCharacteristic(check)) {
                        motorState("idle","无法发起安全配对，请检查板端版本后重连"); return;
                    }
                    checkingPair=true;
                    motorState("idle","首次绑定：请在手机系统提示中输入 SSH 终端的配对码。配对不会启动电机。");
                    timer(120000,()->reset("配对超时，电机未启动，请重新连接"));
                    return;
                }
                session=new byte[8]; random.nextBytes(session); stopping=false;
            } else if(op!=2 || session==null || stopping || writing) return;
            motorWrite(op,value);
        }); }
        @JavascriptInterface public void connection() { ui.post(() -> {
            if (dead) return;
            if (gatt != null || scanning != null) reset("已断开连接");
            else begin();
        }); }
        @JavascriptInterface public void turn(int delta, int from, int to) { ui.post(() -> {
            if (dead || checkingPair || session!=null || event == null || (delta != 1 && delta != -1) ||
                    from < 0 || from >= 7 || to != (from + delta + 7) % 7) return;
            if (queue.size() >= 64) { reset("切换过快，发送队列已满。请重新连接"); return; }
            queue.add(new byte[]{2,(byte)(delta == 1 ? 1 : 2),(byte)from,(byte)to,(byte)++sequence});
            if (!writing) send();
        }); }
    }
    private void motorState(String phase,String message) {
        if(!dead) web.evaluateJavascript("window.motorReply && motorReply("+JSONObject.quote(phase)+","+JSONObject.quote(message)+")",null);
    }
    private void motorWrite(int op,int value) {
        byte[] p=new byte[11]; p[0]=0x44; p[1]=(byte)op; p[2]=(byte)value;
        System.arraycopy(session,0,p,3,8); queue.add(p); if(!writing) send();
    }
    private void stopMotor() {
        if(session!=null && !stopping) { stopping=true; motorWrite(3,0); }
    }

    private void render() {
        if (!dead) web.evaluateJavascript("window.setLink && setLink(" + JSONObject.quote(status) + ","
                + JSONObject.quote(detail) + "," + JSONObject.quote(action) + ")", null);
    }
    private void state(String s,String d,String a) { status=s; detail=d; action=a; render(); }
    private void clearTimer() { if (timeout != null) ui.removeCallbacks(timeout); timeout = null; }
    private void timer(int ms, Runnable fn) { clearTimer(); timeout=fn; ui.postDelayed(fn,ms); }
    private String[] permissions() {
        return Build.VERSION.SDK_INT >= 31 ? new String[]{Manifest.permission.BLUETOOTH_SCAN,
                Manifest.permission.BLUETOOTH_CONNECT} : new String[]{Manifest.permission.ACCESS_FINE_LOCATION};
    }
    private void begin() {
        for (String p : permissions()) if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(permissions(), 20); return;
        }
        try {
            if (adapter == null || !adapter.isEnabled()) { reset("请先在系统设置中打开蓝牙"); return; }
            scan();
        } catch (RuntimeException e) { reset("无法启动蓝牙：" + e.getMessage()); }
    }
    @Override public void onRequestPermissionsResult(int code,String[] names,int[] result) {
        super.onRequestPermissionsResult(code,names,result);
        if (code != 20 || dead) return;
        for (String p : permissions()) if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) {
            reset("未获得蓝牙权限；请在应用权限中允许后重试"); return;
        }
        begin();
    }
    private void scan() {
        scanner=adapter.getBluetoothLeScanner();
        if (scanner==null) { reset("扫描器不可用，请重新开启蓝牙"); return; }
        ArrayList<BluetoothDevice> found=new ArrayList<>();
        ArrayAdapter<String> rows=new ArrayAdapter<>(this, android.R.layout.simple_list_item_1);
        state("正在查找板子","请先在板端启动接收程序","取消");
        picker=new AlertDialog.Builder(this).setTitle("正在查找 FitDeck…")
                .setAdapter(rows,(dlg,which)->{
                    BluetoothDevice target=found.get(which);
                    stopScan(); connect(target);
                }).setNegativeButton("取消",(dlg,id)->reset("已取消搜索"))
                .setOnCancelListener(dlg->reset("已取消搜索")).create();
        picker.show();
        scanning=new ScanCallback() {
            @Override public void onScanResult(int type,ScanResult res) { ui.post(()->{
                if (scanning!=this || found.contains(res.getDevice())) return;
                found.add(res.getDevice()); rows.add("FitDeck  ·  " + res.getDevice().getAddress());
                picker.setTitle("选择板子");
            }); }
            @Override public void onScanFailed(int code) { ui.post(()->{
                if(scanning==this) reset("扫描失败（"+code+"），请稍后重试");
            }); }
        };
        scanner.startScan(Collections.singletonList(new ScanFilter.Builder().setServiceUuid(new ParcelUuid(SERVICE)).build()),
                new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),scanning);
        timer(15000,()->{
            if(found.isEmpty()) reset("未找到板子，请检查板端广播；旧版安卓还需开启定位");
            else { stopRadio(); picker.setTitle("选择已发现的板子"); }
        });
    }
    private void stopRadio() {
        if (scanning!=null && scanner!=null) try { scanner.stopScan(scanning); } catch(RuntimeException ignored) {}
        scanning=null; scanner=null; clearTimer();
    }
    private void stopScan() {
        stopRadio();
        if(picker!=null) { picker.dismiss(); picker=null; }
    }
    private void connect(BluetoothDevice device) {
        state("正在连接","等待板端训练卡服务","取消");
        try {
            gatt=device.connectGatt(this,false,callbacks,BluetoothDevice.TRANSPORT_LE);
            if (gatt==null) { reset("无法建立连接"); return; }
            timer(14000,()->reset("连接超时，请靠近板子后重试"));
        } catch(RuntimeException e) { reset("连接失败，请检查蓝牙权限"); }
    }
    private final BluetoothGattCallback callbacks=new BluetoothGattCallback(){
        @Override public void onConnectionStateChange(BluetoothGatt g,int result,int next) { ui.post(()->{
            if (g!=gatt) return;
            if(result!=BluetoothGatt.GATT_SUCCESS || next==BluetoothProfile.STATE_DISCONNECTED) {
                reset("蓝牙已断开，请重新连接"); return;
            }
            if(next==BluetoothProfile.STATE_CONNECTED) {
                try { if(!g.discoverServices()) reset("无法查询服务"); }
                catch(SecurityException e) { reset("蓝牙权限已关闭"); }
            }
        }); }
        @Override public void onServicesDiscovered(BluetoothGatt g,int result) { ui.post(()->{
            if(g!=gatt) return;
            BluetoothGattService svc=g.getService(SERVICE);
            event=svc==null?null:svc.getCharacteristic(EVENT);
            motor=svc==null?null:svc.getCharacteristic(MOTOR);
            if(result!=0 || event==null || (event.getProperties() & BluetoothGattCharacteristic.PROPERTY_WRITE)==0) {
                reset("设备没有可写的训练卡服务"); return;
            }
            clearTimer(); sequence=0;
            state("已连接 FitDeck","现在滑动卡片，查看板端日志","断开");
        }); }
        @Override public void onCharacteristicRead(BluetoothGatt g,BluetoothGattCharacteristic c,int result) { ui.post(()->{
            if(g!=gatt || !checkingPair || !PAIR_CHECK.equals(c.getUuid())) return;
            checkingPair=false; clearTimer();
            motorState("idle",result==0 ? "安全连接已建立。核对台架和目标后，再点开始调试。" : "未完成安全配对，电机未启动；请检查 SSH 终端后重试");
        }); }
        @Override public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic c,int result) { ui.post(()->{
            if(g!=gatt || !writing || queue.isEmpty()) return;
            byte[] packet=queue.element(); boolean control=packet[0]==0x44;
            if(!(control?MOTOR:EVENT).equals(c.getUuid())) return;
            if(control && result!=0) { reset("电机命令未确认，请检查配对、板端日志与电源"); return; }
            if(result!=0 && packet[0]!=3) { reset("板端未确认写入（"+result+"），请确认已更新 PINX 板端脚本"); return; }
            clearTimer(); queue.remove(); writing=false;
            if(control) {
                if(packet[1]==3) { session=null; stopping=false; motorState("idle","板端已结束会话；请确认实际卸力"); }
                else if(!stopping) motorState("active","板端已接收目标；不是实测轴矩");
            } else if(packet[0]==3) {
                // 1.5 板端不识别 kg 预设；不因此断开翻页或台架调试。
                web.evaluateJavascript(result==0 ? "window.presetAck?.("+packet[2]+")" : "window.presetRejected?.()",null);
            } else state("已连接 FitDeck","板端已收到 · 第 "+(packet[3]+1)+" 张","断开");
            if(!queue.isEmpty()) send();
        }); }
    };
    private void send() {
        writing=true;
        try {
            boolean control=queue.element()[0]==0x44;
            BluetoothGattCharacteristic ch=control?motor:event;
            ch.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
            ch.setValue(queue.element());
            if (!gatt.writeCharacteristic(ch)) { reset("发送未启动，请重新连接"); return; }
            timer(control?3000:7000,()->reset("没有收到板端确认，请查看 SSH 终端后重连"));
        } catch(RuntimeException e) { reset("发送失败，请检查蓝牙"); }
    }
    private void reset(String msg) {
        if(session!=null) motorState("idle","通信中断，未确认卸力；必要时立即硬断电");
        session=null; stopping=false; checkingPair=false; motor=null;
        stopScan(); BluetoothGatt old=gatt; gatt=null; event=null; queue.clear(); writing=false;
        if (old!=null) {
            try { old.disconnect(); } catch(RuntimeException ignored) {}
            try { old.close(); } catch(RuntimeException ignored) {}
        }
        state("未连接板子",msg,"连接板子");
    }
    @Override public void onBackPressed() {
        web.evaluateJavascript("window.pinxBack ? window.pinxBack() : false", value -> {
            if (!dead && !"true".equals(value)) super.onBackPressed();
        });
    }
    @Override public void onResume() { super.onResume(); foreground=true; }
    @Override public void onPause() {
        foreground=false; stopMotor(); super.onPause();
    }
    @Override public void onDestroy() {
        dead=true; reset(""); ui.removeCallbacksAndMessages(null);
        sounds.release(); web.removeJavascriptInterface("Deck"); web.destroy(); super.onDestroy();
    }
}
