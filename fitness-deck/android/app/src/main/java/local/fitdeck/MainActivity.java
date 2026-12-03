package local.fitdeck;

import android.Manifest;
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
import android.net.Uri;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    private static final UUID SERVICE = UUID.fromString("af619001-fb80-42d2-b745-0ee457aa0410");
    private static final UUID EVENT = UUID.fromString("af619002-fb80-42d2-b745-0ee457aa0410");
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
    private boolean writing, dead;
    private int sequence;
    private String status = "未连接板子", detail = "可离线浏览训练卡", action = "连接板子";

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        BluetoothManager manager = (BluetoothManager)getSystemService(BLUETOOTH_SERVICE);
        adapter = manager == null ? null : manager.getAdapter();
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
            @Override public void onPageFinished(WebView v, String url) { render(); }
        });
        web.addJavascriptInterface(new Bridge(), "Deck");
        setContentView(web);
        web.loadUrl("https://pinx.invalid/index.html");
    }

    public final class Bridge {
        @JavascriptInterface public void connection() { ui.post(() -> {
            if (dead) return;
            if (gatt != null || scanning != null) reset("已断开连接");
            else begin();
        }); }
        @JavascriptInterface public void turn(int delta, int from, int to) { ui.post(() -> {
            if (dead || event == null || (delta != 1 && delta != -1) ||
                    from < 0 || from >= 7 || to != (from + delta + 7) % 7) return;
            if (queue.size() >= 64) { reset("切换过快，发送队列已满。请重新连接"); return; }
            queue.add(new byte[]{2,(byte)(delta == 1 ? 1 : 2),(byte)from,(byte)to,(byte)++sequence});
            if (!writing) send();
        }); }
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
            if(result!=0 || event==null || (event.getProperties() & BluetoothGattCharacteristic.PROPERTY_WRITE)==0) {
                reset("设备没有可写的训练卡服务"); return;
            }
            clearTimer(); sequence=0;
            state("已连接 FitDeck","现在滑动卡片，查看板端日志","断开");
        }); }
        @Override public void onCharacteristicWrite(BluetoothGatt g,BluetoothGattCharacteristic c,int result) { ui.post(()->{
            if(g!=gatt || !writing || !EVENT.equals(c.getUuid())) return;
            if(result!=0) { reset("板端未确认写入（"+result+"），请确认已更新 PINX 板端脚本"); return; }
            clearTimer(); int card=queue.remove()[3]+1; writing=false;
            state("已连接 FitDeck","板端已收到 · 第 "+card+" 张","断开");
            if(!queue.isEmpty()) send();
        }); }
    };
    private void send() {
        writing=true;
        try {
            event.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
            event.setValue(queue.element());
            if (!gatt.writeCharacteristic(event)) { reset("发送未启动，请重新连接"); return; }
            timer(7000,()->reset("没有收到板端确认，请查看 SSH 终端后重连"));
        } catch(RuntimeException e) { reset("发送失败，请检查蓝牙"); }
    }
    private void reset(String msg) {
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
    @Override public void onDestroy() {
        dead=true; reset(""); ui.removeCallbacksAndMessages(null);
        web.removeJavascriptInterface("Deck"); web.destroy(); super.onDestroy();
    }
}
