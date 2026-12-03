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
import android.hardware.usb.UsbRequest;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.util.Base64;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeoutException;

/** Z30 USB still-image transport, based on the MIT-licensed upstream UsbPtp.kt. */
@CapacitorPlugin(name = "NikonPtpUsb")
public class NikonPtpUsb extends Plugin {
    private static final int NIKON = 0x04b0, Z30 = 0x0452;
    private static final int OPEN = 0x1002, CLOSE = 0x1003;
    private static final int COMMAND = 1, DATA = 2, RESPONSE = 3, EVENT = 4;
    private static final int OK = 0x2001, ALREADY_OPEN = 0xa002;
    private static final int TIMEOUT = 5000;
    private static final int LIST_LIMIT = 4 * 1024 * 1024;
    private static final int PREVIEW_LIMIT = 8 * 1024 * 1024;
    static final String CACHE_FOLDER = "z30_usb";
    private static final byte[] EMPTY = new byte[0];
    private final ExecutorService calls = Executors.newSingleThreadExecutor();
    private volatile boolean destroyed;
    private Session session;
    private UsbManager manager;
    private Z30Slots slots;
    private String permissionAction;
    private PluginCall waiting;
    private UsbDevice permissionDevice;
    private boolean preferAsyncMedia;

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
        String brand = (Build.MANUFACTURER + " " + Build.BRAND).toLowerCase(Locale.ROOT);
        preferAsyncMedia = Build.VERSION.SDK_INT >= 26 &&
                (brand.contains("xiaomi") || brand.contains("redmi") || brand.contains("poco"));
        File[] stale = new File(context.getCacheDir(), CACHE_FOLDER).listFiles();
        if (stale != null) for (File file : stale) {
            if (System.currentTimeMillis() - file.lastModified() > 24 * 60 * 60 * 1000L) file.delete();
        }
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

    private interface MediaWork { JSObject run(Session camera) throws IOException; }

    private void media(PluginCall call, MediaWork work) {
        submit(call, log -> {
            Session camera = connect(log);
            try {
                camera.asyncIn = preferAsyncMedia;
                return work.run(camera);
            } catch (AsyncInFailed error) {
                // Only retry read-only media commands on a fresh PTP session.
                preferAsyncMedia = false;
                closeSession();
                log.put("UsbRequest 读取失败，重连后使用 Bulk IN");
                return work.run(connect(log));
            } finally {
                camera.asyncIn = false;
                camera.closeRequest();
            }
        });
    }

    @PluginMethod public void connectCamera(PluginCall call) {
        submit(call, log -> {
            connect(log);
            return new JSObject().put("sessionOpen", true);
        });
    }

    @PluginMethod public void listPhotos(PluginCall call) {
        media(call, camera -> {
            int offset = Math.max(0, call.getInt("offset", 0));
            int limit = Math.max(1, Math.min(300, call.getInt("limit", 200)));
            if (offset == 0 || camera.album == null) camera.album = camera.scan();
            int start = Math.min(offset, camera.album.size());
            int end = start + Math.min(limit, camera.album.size() - start);
            JSArray photos = new JSArray();
            for (int i = start; i < end; i++) photos.put(photoJson(camera.album.get(i)));
            return new JSObject().put("photos", photos).put("hasMore", end < camera.album.size());
        });
    }

    private static int handle(PluginCall call) throws IOException {
        Object value = call.getData().opt("handle");
        if (value instanceof Number) {
            long id = ((Number) value).longValue();
            if (id > 0 && id < 0xffffffffL && ((Number) value).doubleValue() == id) return (int) id;
        }
        throw new IOException("USB PTP 照片句柄无效");
    }

    @PluginMethod public void getThumb(PluginCall call) {
        media(call, camera -> {
            int handle = handle(call);
            boolean large = call.getBoolean("large", false);
            byte[] jpeg = large && camera.largeThumb ? camera.thumbnail(PtpUsbMedia.LARGE_THUMB, handle) : null;
            if (jpeg == null) jpeg = camera.thumbnail(PtpUsbMedia.THUMB, handle);
            if (jpeg == null && !large && camera.largeThumb) jpeg = camera.thumbnail(PtpUsbMedia.LARGE_THUMB, handle);
            if (jpeg == null) return download(camera, handle, false);
            return new JSObject().put("dataUrl", "data:image/jpeg;base64," + Base64.encodeToString(jpeg, Base64.NO_WRAP));
        });
    }

    @PluginMethod public void downloadPhoto(PluginCall call) {
        media(call, camera -> download(camera, handle(call), true));
    }

    @PluginMethod public void releasePhoto(PluginCall call) {
        submit(call, log -> {
            File file = cachedPhoto(getContext(), call.getString("uri", ""));
            if (file.exists() && !file.delete()) throw new IOException("无法清理 USB 临时照片");
            return new JSObject();
        });
    }

    static File cachedPhoto(Context context, String value) throws IOException {
        Uri uri = Uri.parse(value);
        if (!"file".equals(uri.getScheme()) || uri.getPath() == null) throw new IOException("USB 临时照片地址无效");
        File file = new File(uri.getPath()).getCanonicalFile();
        File folder = new File(context.getCacheDir(), CACHE_FOLDER).getCanonicalFile();
        if (!folder.equals(file.getParentFile()) || !file.getName().matches("ptp-[0-9]+\\.(jpg|nef)"))
            throw new IOException("USB 临时照片地址无效");
        return file;
    }

    private JSObject download(Session camera, int handle, boolean reportProgress) throws IOException {
        PtpUsbMedia.Photo photo = camera.info(handle);
        if (!photo.isPhoto() || photo.size <= 0 || photo.size > 0xffffffffL - PtpUsbMedia.HEADER_BYTES)
            throw new IOException("相机未提供有效的照片大小");
        File folder = new File(getContext().getCacheDir(), CACHE_FOLDER);
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("无法创建 USB 下载目录");
        if (folder.getUsableSpace() < photo.size) throw new IOException("手机存储空间不足");
        File partial = File.createTempFile("ptp-", ".part", folder);
        File completed = new File(folder, partial.getName().replace(".part", photo.raw ? ".nef" : ".jpg"));
        long[] last = { SystemClock.elapsedRealtime() };
        try {
            if (reportProgress) progress(photo, 0, false);
            try (FileOutputStream output = new FileOutputStream(partial)) {
                camera.download(photo, output, bytes -> {
                    long now = SystemClock.elapsedRealtime();
                    if (reportProgress && now - last[0] >= 150 && bytes < photo.size) {
                        progress(photo, bytes, false);
                        last[0] = now;
                    }
                });
            }
            if (partial.length() != photo.size || !partial.renameTo(completed))
                throw new IOException("USB 原片未能完整保存");
            if (reportProgress) progress(photo, photo.size, true);
            return photoJson(photo).put("uri", Uri.fromFile(completed).toString());
        } finally {
            if (partial.exists()) partial.delete();
        }
    }

    private void progress(PtpUsbMedia.Photo photo, long received, boolean complete) {
        notifyListeners("downloadProgress", new JSObject().put("handle", photo.handle & 0xffffffffL)
                .put("filename", photo.filename).put("received", received).put("total", photo.size)
                .put("complete", complete));
    }

    private static JSObject photoJson(PtpUsbMedia.Photo photo) {
        return new JSObject().put("handle", photo.handle & 0xffffffffL).put("filename", photo.filename)
                .put("captureDate", photo.captureDate).put("size", photo.size).put("format", photo.format)
                .put("storageId", photo.storage & 0xffffffffL).put("isRaw", photo.raw)
                .put("width", photo.width).put("height", photo.height).put("mime", photo.mime());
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
        final PtpUsbMedia.Reader reader = new PtpUsbMedia.Reader(this::receive);
        int transaction;
        boolean alive;
        boolean asyncIn, largeThumb = true;
        UsbRequest request;
        ByteBuffer requestBuffer;
        List<PtpUsbMedia.Photo> album;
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
            byte[] buffer = new byte[4096];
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

        private int receive(byte[] target, long deadline) throws IOException {
            deadline = Math.min(deadline, SystemClock.elapsedRealtime() + TIMEOUT);
            if (asyncIn && Build.VERSION.SDK_INT >= 26) {
                int count = receiveAsync(target, deadline);
                if (count > 0) return count;
            }
            int recovered = 0;
            for (;;) {
                long left = deadline - SystemClock.elapsedRealtime();
                if (left <= 0) throw new IOException("等待 USB 相机数据超时");
                int count = link.bulkTransfer(in, target, target.length, (int) left);
                if (count > 0) return count;
                if (count < 0 && recovered++ < 2 && deadline > SystemClock.elapsedRealtime()) clearHalts();
                SystemClock.sleep(20);
            }
        }

        @android.annotation.TargetApi(26)
        private int receiveAsync(byte[] target, long deadline) throws IOException {
            try {
                if (request == null) {
                    request = new UsbRequest();
                    if (!request.initialize(link, in)) {
                        closeRequest();
                        asyncIn = false;
                        return -1;
                    }
                    requestBuffer = ByteBuffer.allocateDirect(target.length);
                }
                do {
                    requestBuffer.clear();
                    if (!request.queue(requestBuffer)) {
                        closeRequest();
                        asyncIn = false;
                        return -1;
                    }
                    if (link.requestWait(Math.max(1, deadline - SystemClock.elapsedRealtime())) != request)
                        throw new AsyncInFailed(null);
                    int count = requestBuffer.position();
                    if (count > 0) {
                        requestBuffer.flip();
                        requestBuffer.get(target, 0, count);
                        return count;
                    }
                } while (deadline > SystemClock.elapsedRealtime());
            } catch (TimeoutException error) {
                request.cancel();
                throw new AsyncInFailed(error);
            } catch (RuntimeException error) {
                throw new AsyncInFailed(error);
            }
            throw new AsyncInFailed(null);
        }

        private void closeRequest() {
            if (request != null) {
                request.close();
                request = null;
                requestBuffer = null;
            }
        }

        private Packet next(long deadline) throws IOException {
            PtpUsbMedia.Header header = reader.header(deadline);
            if (header.bytes > LIST_LIMIT) throw new IOException("USB PTP 控制数据长度异常");
            return new Packet(header.type, header.code, header.transaction, reader.bytes((int) header.bytes, deadline));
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

        private byte[] mediaData(int op, int limit, int... parameters) throws IOException {
            try {
                int tx = ++transaction;
                send(COMMAND, op, tx, TIMEOUT, EMPTY, parameters);
                return reader.data(op, tx, limit);
            } catch (PtpUsbMedia.Rejected error) {
                throw error;
            } catch (IOException error) {
                alive = false;
                throw error;
            }
        }

        PtpUsbMedia.Photo info(int handle) throws IOException {
            return new PtpUsbMedia.Photo(handle, mediaData(PtpUsbMedia.INFO, 64 * 1024, handle));
        }

        List<PtpUsbMedia.Photo> scan() throws IOException {
            Set<Integer> handles = new LinkedHashSet<>();
            for (int storage : PtpUsbMedia.ids(mediaData(PtpUsbMedia.STORAGE_IDS, 64 * 1024))) {
                int[] ids = PtpUsbMedia.ids(mediaData(PtpUsbMedia.HANDLES, LIST_LIMIT, storage, 0, 0));
                for (int id : ids) handles.add(id);
            }
            List<PtpUsbMedia.Photo> photos = new ArrayList<>();
            for (int id : handles) {
                try {
                    PtpUsbMedia.Photo photo = info(id);
                    if (photo.isPhoto()) photos.add(photo);
                } catch (PtpUsbMedia.Rejected error) {
                    if (error.code != 0x2009) throw error; // Object removed during the scan.
                }
            }
            Collections.sort(photos, (left, right) -> {
                int date = right.captureDate.compareTo(left.captureDate);
                return date != 0 ? date : Long.compare(right.handle & 0xffffffffL, left.handle & 0xffffffffL);
            });
            return photos;
        }

        byte[] thumbnail(int op, int handle) throws IOException {
            try {
                byte[] data = mediaData(op, PREVIEW_LIMIT, handle);
                return PtpUsbMedia.jpeg(data) ? data : null;
            } catch (PtpUsbMedia.Rejected error) {
                if (op == PtpUsbMedia.LARGE_THUMB && error.code == 0x2005) largeThumb = false;
                if (error.code == 0x2009) throw error;
                return null;
            }
        }

        void download(PtpUsbMedia.Photo photo, FileOutputStream output, PtpUsbMedia.Progress progress)
                throws IOException {
            try {
                int tx = ++transaction;
                send(COMMAND, PtpUsbMedia.OBJECT, tx, TIMEOUT, EMPTY, photo.handle);
                reader.data(PtpUsbMedia.OBJECT, tx, photo.size, photo.size, output, progress);
            } catch (PtpUsbMedia.Rejected error) {
                throw error;
            } catch (IOException error) {
                alive = false;
                throw error;
            }
        }

        void close() {
            if (alive) try {
                send(COMMAND, CLOSE, ++transaction, 800, EMPTY);
                response(transaction, 300);
            } catch (IOException ignored) {
                // Unplugging may interrupt the final transaction.
            }
            alive = false;
            closeRequest();
            link.releaseInterface(face);
            link.close();
        }
    }

    private static final class AsyncInFailed extends IOException {
        AsyncInFailed(Exception error) { super("UsbRequest 读取失败", error); }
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
