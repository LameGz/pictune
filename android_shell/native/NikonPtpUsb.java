package com.pictune.studio;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.hardware.usb.UsbConstants;
import android.hardware.usb.UsbDevice;
import android.hardware.usb.UsbDeviceConnection;
import android.hardware.usb.UsbEndpoint;
import android.hardware.usb.UsbInterface;
import android.hardware.usb.UsbManager;
import android.os.Build;
import android.os.SystemClock;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Z30 USB still-image transport, based on the MIT-licensed upstream UsbPtp.kt. */
@CapacitorPlugin(name = "NikonPtpUsb")
public class NikonPtpUsb extends Plugin {
    private static final int NIKON = 0x04b0, Z30 = 0x0452;
    private static final int OPEN = 0x1002, CLOSE = 0x1003;
    private static final int COMMAND = 1, DATA = 2, RESPONSE = 3, EVENT = 4;
    private static final int OK = 0x2001, ALREADY_OPEN = 0xa002;
    private static final int TIMEOUT = 5000;
    private static final byte[] EMPTY = new byte[0];
    private final ExecutorService calls = Executors.newSingleThreadExecutor();
    private volatile boolean destroyed;
    private Session session;
    private UsbManager manager;
    private Z30Slots slots;
    private String permissionAction;
    private PluginCall waiting;
    private UsbDevice permissionDevice;

    private final BroadcastReceiver permissionReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (!permissionAction.equals(intent.getAction())) return;
            synchronized (NikonPtpUsb.this) {
                if (waiting == null) return;
                // Check the original device directly; the immutable intent needs no extras.
                boolean granted = manager.hasPermission(permissionDevice);
                waiting.resolve(new JSObject().put("granted", granted));
                waiting = null;
                permissionDevice = null;
            }
        }
    };

    @Override public void load() {
        Context context = getContext();
        manager = (UsbManager) context.getSystemService(Context.USB_SERVICE);
        slots = new Z30Slots(new File(context.getFilesDir(), "z30_backups"));
        permissionAction = context.getPackageName() + ".Z30_USB_PERMISSION";
        IntentFilter filter = new IntentFilter(permissionAction);
        if (Build.VERSION.SDK_INT >= 33)
            context.registerReceiver(permissionReceiver, filter, Context.RECEIVER_NOT_EXPORTED);
        else context.registerReceiver(permissionReceiver, filter);
    }

    private static boolean isZ30(UsbDevice device) {
        return device.getVendorId() == NIKON && device.getProductId() == Z30;
    }

    private UsbDevice device() throws IOException {
        UsbDevice selected = null;
        if (manager != null) for (UsbDevice device : manager.getDeviceList().values()) {
            if (!isZ30(device)) continue;
            if (selected != null) throw new IOException("请只连接一台 Nikon Z30");
            selected = device;
        }
        if (selected == null) throw new IOException("未检测到 Nikon Z30。请用 USB-C 数据线直连并唤醒相机");
        return selected;
    }

    private interface Work { JSObject run(JSArray log) throws IOException; }

    private synchronized void submit(PluginCall call, Work work) {
        if (destroyed) { call.reject("USB 连接已关闭"); return; }
        calls.execute(() -> {
            JSArray log = new JSArray();
            try { call.resolve(work.run(log)); }
            catch (IOException | RuntimeException error) {
                call.reject(error.getMessage(), error, new JSObject().put("log", log));
            }
        });
    }

    @PluginMethod public void getStatus(PluginCall call) {
        submit(call, log -> {
            JSArray devices = new JSArray();
            if (manager != null) {
                if (session != null && (!session.alive ||
                        !manager.getDeviceList().containsKey(session.device.getDeviceName()))) closeSession();
                for (UsbDevice device : manager.getDeviceList().values()) {
                    if (!isZ30(device)) continue;
                    devices.put(new JSObject().put("deviceId", device.getDeviceId())
                            .put("vendorId", NIKON).put("productId", Z30)
                            .put("permission", manager.hasPermission(device))
                            .put("sessionOpen", session != null && session.device.equals(device)));
                }
            }
            return new JSObject().put("devices", devices).put("sessionOpen", session != null);
        });
    }

    @PluginMethod public synchronized void requestPermission(PluginCall call) {
        if (destroyed || waiting != null) { call.reject("USB 授权不可用或已有授权请求"); return; }
        try {
            UsbDevice device = device();
            if (manager.hasPermission(device)) {
                call.resolve(new JSObject().put("granted", true));
                return;
            }
            waiting = call;
            permissionDevice = device;
            Intent intent = new Intent(permissionAction).setPackage(getContext().getPackageName());
            PendingIntent result = PendingIntent.getBroadcast(getContext(), device.getDeviceId(), intent,
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_ONE_SHOT);
            manager.requestPermission(device, result);
        } catch (IOException | RuntimeException error) {
            waiting = null;
            permissionDevice = null;
            call.reject(error.getMessage(), error);
        }
    }

    @PluginMethod public void readSlots(PluginCall call) {
        submit(call, log -> slots.read(connect(log), log));
    }

    @PluginMethod public void writeSlot(PluginCall call) {
        submit(call, log -> {
            byte[] payload = Z30Slots.input(call);
            return slots.write(connect(log), call, payload, log);
        });
    }

    @PluginMethod public void listBackups(PluginCall call) {
        submit(call, log -> slots.listBackups());
    }

    @PluginMethod public void restoreBackup(PluginCall call) {
        submit(call, log -> {
            byte[] payload = slots.loadBackup(call);
            return slots.write(connect(log), call, payload, log);
        });
    }

    @PluginMethod public void disconnect(PluginCall call) {
        submit(call, log -> {
            closeSession();
            return new JSObject().put("sessionOpen", false);
        });
    }

    @Override protected synchronized void handleOnDestroy() {
        destroyed = true;
        getContext().unregisterReceiver(permissionReceiver);
        if (waiting != null) waiting.reject("USB 授权已取消");
        waiting = null;
        permissionDevice = null;
        calls.execute(this::closeSession);
        calls.shutdown();
        super.handleOnDestroy();
    }

    private void closeSession() {
        if (session != null) {
            session.close();
            session = null;
        }
    }

    private Session connect(JSArray log) throws IOException {
        UsbDevice device = device();
        if (!manager.hasPermission(device)) throw new IOException("请先允许访问 Z30 USB 设备");
        if (session != null && session.alive && session.device.equals(device)) {
            session.log = log;
            return session;
        }
        closeSession();
        for (int i = 0; i < device.getInterfaceCount(); i++) {
            UsbInterface face = device.getInterface(i);
            if (face.getInterfaceClass() != UsbConstants.USB_CLASS_STILL_IMAGE) continue;
            UsbEndpoint in = null, out = null;
            for (int j = 0; j < face.getEndpointCount(); j++) {
                UsbEndpoint ep = face.getEndpoint(j);
                if (ep.getType() != UsbConstants.USB_ENDPOINT_XFER_BULK) continue;
                if (ep.getDirection() == UsbConstants.USB_DIR_IN) in = ep;
                else out = ep;
            }
            if (in == null || out == null) continue;
            IOException last = null;
            for (int attempt = 1; attempt <= 3; attempt++) {
                UsbDeviceConnection link = manager.openDevice(device);
                if (link == null) throw new IOException("无法打开 Z30 USB 设备");
                if (!link.claimInterface(face, true)) {
                    link.close();
                    throw new IOException("无法取得 Z30 PTP 接口");
                }
                Session candidate = new Session(device, link, face, in, out, log);
                try {
                    log.put("USB 握手 " + attempt + "/3");
                    candidate.open();
                    session = candidate;
                    return session;
                } catch (IOException error) {
                    log.put(error.getMessage());
                    candidate.close();
                    last = error;
                    SystemClock.sleep(250);
                }
            }
            throw last;
        }
        throw new IOException("Z30 未提供 PTP Bulk IN/OUT 接口");
    }

    private static final class Session implements Z30Slots.Transport {
        final UsbDevice device;
        final UsbDeviceConnection link;
        final UsbInterface face;
        final UsbEndpoint in, out;
        final byte[] buffer = new byte[4096];
        int cursor, end, transaction;
        boolean alive;
        JSArray log;

        Session(UsbDevice device, UsbDeviceConnection link, UsbInterface face, UsbEndpoint in,
                UsbEndpoint out, JSArray log) {
            this.device = device; this.link = link; this.face = face;
            this.in = in; this.out = out; this.log = log;
        }

        void open() throws IOException {
            SystemClock.sleep(200);
            int reset = link.controlTransfer(0x21, 0x66, 0, face.getId(), null, 0, 1000);
            log.put("PTP Class Reset → " + reset);
            clearHalts();
            for (int i = 0; i < 4; i++) {
                int count = link.bulkTransfer(in, buffer, buffer.length, 200);
                if (count <= 0) break;
                log.put("清理残留数据 " + count + " 字节");
            }
            send(COMMAND, OPEN, 0, TIMEOUT, EMPTY, 1);
            int code = response(0, TIMEOUT);
            if (code == ALREADY_OPEN || code == 0x201e) {
                log.put("相机会话已打开，关闭后重新建立");
                send(COMMAND, CLOSE, 0, TIMEOUT, EMPTY);
                response(0, TIMEOUT);
                send(COMMAND, OPEN, 0, TIMEOUT, EMPTY, 1);
                code = response(0, TIMEOUT);
            }
            if (code != OK) throw cameraError(OPEN, code);
            alive = true;
            log.put("OpenSession(1) 已建立，事务号 0");
        }

        private void clearHalts() {
            int a = link.controlTransfer(0x02, 0x01, 0, in.getAddress(), null, 0, 1000);
            int b = link.controlTransfer(0x02, 0x01, 0, out.getAddress(), null, 0, 1000);
            log.put("清理 Bulk HALT → IN " + a + " / OUT " + b);
        }

        private void send(int type, int op, int tx, int timeout, byte[] payload, int... params) throws IOException {
            ByteBuffer packet = little(12 + 4 * params.length + payload.length);
            packet.putInt(packet.capacity()).putShort((short) type).putShort((short) op).putInt(tx);
            for (int code : params) packet.putInt(code);
            packet.put(payload);
            for (int offset = 0; offset < packet.capacity();) {
                int count = link.bulkTransfer(out, packet.array(), offset, packet.capacity() - offset, timeout);
                if (count <= 0) {
                    clearHalts();
                    throw new IOException("USB " + (type == DATA ? "数据" : "指令")
                            + "阶段传输失败，已发 " + offset + " 字节");
                }
                offset += count;
            }
        }

        private void receive(byte[] target, long deadline) throws IOException {
            int recovered = 0;
            for (int offset = 0; offset < target.length;) {
                if (cursor == end) {
                    long left = deadline - SystemClock.elapsedRealtime();
                    if (left <= 0) throw new IOException("等待 USB 相机数据超时");
                    int count = link.bulkTransfer(in, buffer, buffer.length, (int) left);
                    if (count <= 0) {
                        if (count < 0 && recovered++ < 2 && deadline > SystemClock.elapsedRealtime()) clearHalts();
                        SystemClock.sleep(20);
                        continue;
                    }
                    cursor = 0;
                    end = count;
                }
                int count = Math.min(end - cursor, target.length - offset);
                System.arraycopy(buffer, cursor, target, offset, count);
                offset += count;
                cursor += count;
            }
        }

        private Packet next(long deadline) throws IOException {
            byte[] header = new byte[12];
            receive(header, deadline);
            ByteBuffer fields = ByteBuffer.wrap(header).order(ByteOrder.LITTLE_ENDIAN);
            int length = fields.getInt(), type = fields.getShort() & 0xffff, code = fields.getShort() & 0xffff;
            int tx = fields.getInt();
            if (length < 12 || length > 4096) throw new IOException("USB PTP 数据长度异常");
            byte[] body = new byte[length - 12];
            receive(body, deadline);
            return new Packet(type, code, tx, body);
        }

        private int response(int tx, int timeout) throws IOException {
            long deadline = SystemClock.elapsedRealtime() + timeout;
            Packet packet;
            do { packet = next(deadline); } while (packet.type == EVENT);
            if (packet.type != RESPONSE || packet.tx != tx) throw new IOException("USB 握手响应不匹配");
            return packet.code;
        }

        private byte[] exchange(int op, int address, byte[] outgoing) throws IOException {
            if (!alive) throw new IOException("USB PTP 会话已关闭");
            try {
                int tx = ++transaction;
                send(COMMAND, op, tx, TIMEOUT, EMPTY, address, 0);
                if (outgoing != null) send(DATA, op, tx, TIMEOUT, outgoing);
                long deadline = SystemClock.elapsedRealtime() + TIMEOUT;
                byte[] result = null;
                for (;;) {
                    Packet p = next(deadline);
                    if (p.type == EVENT) continue;
                    if (p.tx != tx) throw new IOException("USB PTP 事务号不匹配");
                    if (p.type == RESPONSE) {
                        if (p.code != OK && !(p.code == 0x2002 && op == Z30Slots.GET && result != null))
                            throw cameraError(op, p.code);
                        return result == null ? EMPTY : result;
                    }
                    if (p.type != DATA || p.code != op || result != null)
                        throw new IOException("USB PTP 数据阶段不匹配");
                    result = p.data;
                }
            } catch (Z30Slots.CameraError error) {
                throw error;
            } catch (IOException error) {
                alive = false;
                throw error;
            }
        }

        @Override public byte[] read(int address) throws IOException { return exchange(Z30Slots.GET, address, null); }
        @Override public void write(int address, byte[] payload) throws IOException { exchange(Z30Slots.SET, address, payload); }

        void close() {
            if (alive) try {
                send(COMMAND, CLOSE, ++transaction, 800, EMPTY);
                response(transaction, 300);
            } catch (IOException ignored) {
                // Unplugging may interrupt the final transaction.
            }
            alive = false;
            link.releaseInterface(face);
            link.close();
        }
    }

    private static ByteBuffer little(int size) { return ByteBuffer.allocate(size).order(ByteOrder.LITTLE_ENDIAN); }

    private static Z30Slots.CameraError cameraError(int op, int code) {
        return new Z30Slots.CameraError(String.format(java.util.Locale.ROOT, "相机指令 0x%04X 返回 0x%04X", op, code));
    }

    private static final class Packet {
        final int type, code, tx;
        final byte[] data;
        Packet(int type, int code, int tx, byte[] data) {
            this.type = type; this.code = code; this.tx = tx; this.data = data;
        }
    }
}
