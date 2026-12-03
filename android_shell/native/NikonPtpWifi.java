package com.pictune.studio;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.RouteInfo;
import android.util.Base64;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.File;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.text.ParsePosition;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.locks.ReentrantLock;
import org.json.JSONObject;

/** PTP/IP photo import and experimental Z30 slot I/O. */
@CapacitorPlugin(name = "NikonPtpWifi")
public class NikonPtpWifi extends Plugin {
    private static final String DEFAULT_HOST = "192.168.1.1";
    private static final int DEFAULT_PORT = 15740;
    private static final int PROBE_SECONDS = 8;
    private static final int MAX_DATA = 128 * 1024 * 1024;
    private static final int INIT_COMMAND = 1, COMMAND_ACK = 2, INIT_EVENT = 3, EVENT_ACK = 4;
    private static final int REQUEST = 6, RESPONSE = 7, EVENT = 8;
    private static final int START_DATA = 9, DATA = 10, END_DATA = 12, PROBE = 13, REPLY = 14;
    private static final int OPEN_SESSION = 0x1002, CLOSE_SESSION = 0x1003;
    private static final int HANDLES = 0x1007, INFO = 0x1008, OBJECT = 0x1009, THUMB = 0x100A;
    private static final int PROPERTY = 0x1015, NIKON_LARGE_THUMB = 0x90C4, NIKON_LSS = 0x9522;
    private static final int BATTERY = 0x5001, OBJECT_ADDED = 0x4002, OK = 0x2001;
    private static final int FORMAT_JPEG = 0x3801, FORMAT_RAW = 0x3000, FORMAT_FOLDER = 0x3001;
    private final ExecutorService calls = Executors.newSingleThreadExecutor();
    private final AtomicReference<Connection> active = new AtomicReference<>();
    private volatile boolean destroyed;

    private interface RequestWork {
        JSObject run() throws IOException;
    }

    private void submit(PluginCall call, RequestWork work) {
        if (destroyed) {
            call.reject("相机连接已关闭");
            return;
        }
        calls.execute(() -> {
            try {
                call.resolve(work.run());
            } catch (IOException | RuntimeException error) {
                call.reject(message(error));
            }
        });
    }

    @PluginMethod public void connect(PluginCall call) {
        submit(call, () -> {
            String host = call.getString("host", DEFAULT_HOST).trim();
            int port = call.getInt("port", DEFAULT_PORT);
            String name = call.getString("deviceName", "PicTune Pocket").trim();
            if (port < 1 || port > 65535 || name.isEmpty() || name.length() > 80 || name.indexOf(0) >= 0 ||
                    !host.matches("(?:[0-9]{1,3}\\.){3}[0-9]{1,3}|[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]+")) {
                throw new IOException("请输入有效的相机 IP、端口和设备名称");
            }
            Connection previous = active.get();
            if (previous != null && previous.host.equals(host) && previous.port == port) return status(previous);
            disconnectActive();
            InetAddress address = InetAddress.getByName(host);
            Connection camera = new Connection(host, port, wifiFor(address));
            try {
                camera.open(address, deviceGuid(), name);
                if (destroyed) throw new IOException("相机连接已关闭");
                active.set(camera);
                camera.startEvents();
                publishConnection(camera, "已连接");
                return status(camera);
            } catch (IOException | RuntimeException error) {
                active.compareAndSet(camera, null);
                camera.close();
                publishConnection(null, message(error));
                throw error;
            }
        });
    }

    @PluginMethod public void disconnect(PluginCall call) {
        submit(call, () -> {
            disconnectActive();
            publishConnection(null, "已断开");
            return status(null);
        });
    }

    @PluginMethod public void getStatus(PluginCall call) {
        call.resolve(status(active.get()));
    }

    @PluginMethod public void listPhotos(PluginCall call) {
        submit(call, () -> {
            Connection camera = requireConnection();
            String format = call.getString("format", "all");
            int limit = call.getInt("limit", 200);
            int offset = call.getInt("offset", 0);
            if ((!format.equals("all") && !format.equals("jpeg") && !format.equals("raw")) ||
                    limit < 1 || limit > 2000 || offset < 0) throw new IOException("照片列表参数无效");
            JSArray rows = new JSArray();
            for (Photo photo : camera.list(format, limit, offset)) rows.put(photo.json());
            return new JSObject().put("photos", rows);
        });
    }

    @PluginMethod public void getThumb(PluginCall call) {
        submit(call, () -> new JSObject().put("dataUrl",
                jpegUrl(requireConnection().thumbnail(handle(call), call.getBoolean("large", false)))));
    }

    @PluginMethod public void fetchPhoto(PluginCall call) {
        submit(call, () -> {
            Connection camera = requireConnection();
            Photo photo = camera.info(handle(call));
            if (!photo.isPhoto()) throw new IOException("请选择静态照片");
            String mode = call.getString("mode", "preview_fhd");
            if (!mode.equals("original") && !mode.equals("preview_fhd") && !mode.equals("embedded") && !mode.equals("archive"))
                throw new IOException("传输模式无效");
            byte[] image = null;
            if (mode.equals("preview_fhd") || photo.raw && mode.equals("original")) {
                image = camera.optionalJpeg(NIKON_LSS, photo.handle, 3);
                if (image == null) image = camera.optionalJpeg(NIKON_LARGE_THUMB, photo.handle);
                if (image == null && photo.raw) image = camera.thumbnail(photo.handle, false);
            }
            boolean preview = image != null;
            if (image == null) {
                image = camera.exchange(OBJECT, photo.handle);
                if (photo.size != 0 && photo.size != image.length) throw new IOException("相机原图传输不完整");
            }
            String dataUrl = photo.raw && !preview
                    ? "data:image/x-nikon-nef;base64," + Base64.encodeToString(image, Base64.NO_WRAP)
                    : jpegUrl(image);
            return photo.json().put("dataUrl", dataUrl).put("preview", preview);
        });
    }

    private Z30Slots controls() {
        return new Z30Slots(new File(getContext().getFilesDir(), "z30_wifi_backups"));
    }

    private Connection requireZ30() throws IOException {
        Connection camera = requireConnection();
        if (!camera.name.toUpperCase(Locale.ROOT).matches(".*\\bZ[ -]*30\\b.*"))
            throw new IOException("Wi-Fi 直写仅向标识为 Nikon Z30 的连接开放");
        return camera;
    }

    @PluginMethod public void readPictureControlSlots(PluginCall call) {
        submit(call, () -> {
            Connection camera = requireZ30();
            camera.commandLock.lock();
            try { return controls().read(camera, new JSArray()).put("experimental", true); }
            finally { camera.commandLock.unlock(); }
        });
    }

    @PluginMethod public void writePictureControlSlot(PluginCall call) {
        submit(call, () -> writeControl(call, false));
    }

    @PluginMethod public void restorePictureControlBackup(PluginCall call) {
        submit(call, () -> writeControl(call, true));
    }

    @PluginMethod public void listPictureControlBackups(PluginCall call) {
        submit(call, () -> controls().listBackups());
    }

    private JSObject writeControl(PluginCall call, boolean restore) throws IOException {
        Connection camera = requireZ30();
        Z30Slots controls = controls();
        byte[] data = restore ? controls.loadBackup(call) : Z30Slots.input(call);
        camera.commandLock.lock();
        try { return controls.write(camera, call, data, new JSArray()).put("experimental", true); }
        finally { camera.commandLock.unlock(); }
    }

    private byte[] deviceGuid() {
        android.content.SharedPreferences prefs =
                getContext().getSharedPreferences("NikonPtpWifi", Context.MODE_PRIVATE);
        String saved = prefs.getString("initiator_guid", null);
        UUID uuid = saved == null ? UUID.randomUUID() : UUID.fromString(saved);
        if (saved == null) prefs.edit().putString("initiator_guid", uuid.toString()).apply();
        return ByteBuffer.allocate(16).putLong(uuid.getMostSignificantBits()).putLong(uuid.getLeastSignificantBits()).array();
    }

    @SuppressWarnings("deprecation")
    private Network wifiFor(InetAddress address) throws IOException {
        ConnectivityManager manager =
                (ConnectivityManager) getContext().getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) throw new IOException("无法读取安卓网络状态");
        Network selected = null;
        int bestPrefix = -2;
        // A shared snapshot selects the same Wi-Fi route for the two outgoing channels.
        for (Network network : manager.getAllNetworks()) {
            NetworkCapabilities capabilities = manager.getNetworkCapabilities(network);
            if (capabilities == null || !capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) continue;
            int prefix = -1;
            LinkProperties properties = manager.getLinkProperties(network);
            if (properties != null) {
                for (RouteInfo route : properties.getRoutes()) {
                    if (route.getDestination().contains(address)) {
                        prefix = Math.max(prefix, route.getDestination().getPrefixLength());
                    }
                }
            }
            if (prefix > bestPrefix) {
                bestPrefix = prefix;
                selected = network;
            }
        }
        if (selected == null) throw new IOException("请先在安卓设置中连接相机热点或同一 Wi-Fi");
        return selected;
    }

    private Connection requireConnection() throws IOException {
        Connection camera = active.get();
        if (camera == null) throw new IOException("请先连接 Z30 相机");
        return camera;
    }

    private static int handle(PluginCall call) throws IOException {
        Object value = call.getData().opt("handle");
        if (value instanceof Number) {
            long id = ((Number) value).longValue();
            if (id > 0 && id <= 0xffffffffL && ((Number) value).doubleValue() == id) return (int) id;
        }
        throw new IOException("照片句柄无效");
    }

    private static JSObject status(Connection camera) {
        return new JSObject().put("state", camera == null ? "disconnected" : "connected")
                .put("cameraName", camera == null ? "" : camera.name)
                .put("battery", camera == null || camera.battery == null ? JSONObject.NULL : camera.battery)
                .put("host", camera == null ? DEFAULT_HOST : camera.host)
                .put("port", camera == null ? DEFAULT_PORT : camera.port)
                .put("connectionId", camera == null ? JSONObject.NULL : camera.id);
    }

    private void publishConnection(Connection camera, String message) {
        getBridge().execute(() -> {
            if (!destroyed && active.get() == camera) {
                notifyListeners("connectionChanged", status(camera).put("message", message));
            }
        });
    }

    private void disconnectActive() {
        Connection camera = active.getAndSet(null);
        if (camera != null) {
            try {
                camera.exchange(CLOSE_SESSION);
            } catch (IOException ignored) {
                // The transport still needs to close if the camera has already gone away.
            } finally {
                camera.close();
            }
        }
    }

    @Override protected void handleOnDestroy() {
        destroyed = true;
        calls.execute(this::disconnectActive);
        calls.shutdown();
        super.handleOnDestroy();
    }

    private static String message(Throwable error) {
        return error.getMessage() == null ? "相机通信失败" : error.getMessage();
    }

    private static boolean isJpeg(byte[] data) {
        return data.length >= 3 && (data[0] & 255) == 255 && (data[1] & 255) == 216 && (data[2] & 255) == 255;
    }

    private static String jpegUrl(byte[] data) throws IOException {
        if (!isJpeg(data)) throw new IOException("相机未提供可用的 JPEG 图像");
        return "data:image/jpeg;base64," + Base64.encodeToString(data, Base64.NO_WRAP);
    }

    private static ByteBuffer buffer(byte[] data) {
        return ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
    }

    private static ByteBuffer buffer(int size) {
        return ByteBuffer.allocate(size).order(ByteOrder.LITTLE_ENDIAN);
    }

    private static class Packet {
        final int kind;
        final byte[] data;

        Packet(DataInputStream stream) throws IOException {
            byte[] header = new byte[8];
            stream.readFully(header);
            ByteBuffer fields = buffer(header);
            int length = fields.getInt();
            kind = fields.getInt();
            if (length < 8 || length > MAX_DATA + 12) throw new IOException("PTP/IP 数据包长度异常");
            data = new byte[length - 8];
            stream.readFully(data);
        }
    }

    private static class PtpResponse extends Z30Slots.CameraError {
        private static final long serialVersionUID = 1L;
        final int code;

        PtpResponse(int operation, int code) {
            super(String.format(Locale.ROOT, "相机操作 0x%04X 返回 0x%04X", operation, code));
            this.code = code;
        }
    }

    private static class Photo {
        final int handle, format;
        final long size;
        final String filename, captureDate;
        final boolean raw;

        Photo(int handle, byte[] data) throws IOException {
            if (data.length < 53) throw new IOException("ObjectInfo 数据不完整");
            this.handle = handle;
            ByteBuffer info = buffer(data);
            format = info.getShort(4) & 0xffff;
            size = info.getInt(8) & 0xffffffffL;
            info.position(52);
            filename = readString(info);
            captureDate = parseDate(readString(info));
            String lower = filename.toLowerCase(Locale.ROOT);
            raw = lower.endsWith(".nef") || lower.endsWith(".nrw");
        }

        boolean isPhoto() {
            String lower = filename.toLowerCase(Locale.ROOT);
            return format != FORMAT_FOLDER && (format == FORMAT_JPEG || raw ||
                    lower.endsWith(".jpg") || lower.endsWith(".jpeg"));
        }

        JSObject json() {
            return new JSObject().put("handle", handle & 0xffffffffL).put("filename", filename)
                    .put("captureDate", captureDate).put("isRaw", raw).put("size", size).put("format", format);
        }

        private static String readString(ByteBuffer info) throws IOException {
            if (!info.hasRemaining()) throw new IOException("ObjectInfo 缺少字符串");
            int length = (info.get() & 255) * 2;
            if (length > info.remaining()) throw new IOException("ObjectInfo 字符串不完整");
            byte[] text = new byte[length];
            info.get(text);
            String value = new String(text, StandardCharsets.UTF_16LE);
            return value.endsWith("\0") ? value.substring(0, value.length() - 1) : value;
        }

        private static String parseDate(String value) {
            if (value.length() < 15) return "";
            String date = value.substring(0, 15);
            if (!date.matches("[0-9]{8}T[0-9]{6}")) return "";
            SimpleDateFormat input = new SimpleDateFormat("yyyyMMdd'T'HHmmss", Locale.ROOT);
            input.setTimeZone(TimeZone.getTimeZone("UTC"));
            input.setLenient(false);
            if (input.parse(date, new ParsePosition(0)) == null) return "";
            return date.substring(0, 4) + "-" + date.substring(4, 6) + "-" + date.substring(6, 11) +
                    ":" + date.substring(11, 13) + ":" + date.substring(13, 15);
        }
    }

    private class Connection implements Z30Slots.Transport {
        final String host;
        final int port;
        final Network wifi;
        final String id = UUID.randomUUID().toString();
        final AtomicBoolean closed = new AtomicBoolean();
        final ReentrantLock commandLock = new ReentrantLock(true);
        final Object eventWrite = new Object();
        final Map<String, List<Photo>> albums = new HashMap<>();
        final ScheduledExecutorService probe = Executors.newSingleThreadScheduledExecutor();
        Socket command, events;
        DataInputStream commandIn, eventIn;
        int transaction;
        String name;
        Integer battery;

        Connection(String host, int port, Network wifi) {
            this.host = host;
            this.port = port;
            this.wifi = wifi;
        }

        Socket dial(InetAddress address) throws IOException {
            Socket socket = new Socket();
            try {
                wifi.bindSocket(socket);
                socket.connect(new InetSocketAddress(address, port), 8000);
                socket.setSoTimeout(8000);
                return socket;
            } catch (IOException | RuntimeException error) {
                closeSocket(socket);
                throw error;
            }
        }

        void open(InetAddress address, byte[] guid, String device) throws IOException {
            command = dial(address);
            commandIn = new DataInputStream(command.getInputStream());
            byte[] title = (device + "\0").getBytes(StandardCharsets.UTF_16LE);
            send(command, INIT_COMMAND, buffer(20 + title.length).put(guid).put(title).putInt(0x00010000).array());
            Packet ack = new Packet(commandIn);
            int length = ack.data.length;
            if (ack.kind != COMMAND_ACK || length < 26 || length % 2 != 0 ||
                    ack.data[length - 6] != 0 || ack.data[length - 5] != 0) {
                throw new IOException("相机未接受 PTP/IP 握手，请检查相机的连接或配对提示");
            }
            int connectionNumber = buffer(ack.data).getInt();
            name = new String(ack.data, 20, length - 26, StandardCharsets.UTF_16LE);
            events = dial(address);
            eventIn = new DataInputStream(events.getInputStream());
            send(events, INIT_EVENT, buffer(4).putInt(connectionNumber).array());
            if (new Packet(eventIn).kind != EVENT_ACK) throw new IOException("相机事件通道握手失败");
            exchange(OPEN_SESSION, 1);
            startProbe();
            try {
                byte[] value = exchange(PROPERTY, BATTERY);
                if (value.length > 0 && (value[0] & 255) <= 100) battery = value[0] & 255;
            } catch (PtpResponse ignored) {
                // BatteryLevel is optional.
            }
            command.setSoTimeout(30000);
            events.setSoTimeout(24000);
        }

        void startProbe() {
            probe.scheduleAtFixedRate(() -> {
                try {
                    sendEvent(PROBE);
                } catch (IOException error) {
                    fail(error);
                }
            }, PROBE_SECONDS, PROBE_SECONDS, TimeUnit.SECONDS);
        }

        void startEvents() {
            new Thread(this::listen, "nikon-ptpip-events").start();
        }

        void listen() {
            try {
                while (!closed.get()) {
                    Packet packet = new Packet(eventIn);
                    if (packet.kind == PROBE) sendEvent(REPLY);
                    if (packet.kind != EVENT || packet.data.length < 10) continue;
                    ByteBuffer data = buffer(packet.data);
                    if ((data.getShort() & 0xffff) != OBJECT_ADDED) continue;
                    try {
                        Photo photo = info(data.getInt(6));
                        if (photo.isPhoto()) getBridge().execute(() -> {
                            if (!destroyed && active.get() == this) {
                                notifyListeners("photoAdded", photo.json().put("connectionId", id));
                            }
                        });
                    } catch (PtpResponse ignored) {
                        // The object may be removed before its metadata is queried.
                    }
                }
            } catch (IOException error) {
                fail(error);
            }
        }

        void sendEvent(int kind) throws IOException {
            synchronized (eventWrite) {
                send(events, kind, new byte[0]);
            }
        }

        void fail(IOException error) {
            close();
            if (active.compareAndSet(this, null)) publishConnection(null, message(error));
        }

        void close() {
            if (closed.compareAndSet(false, true)) {
                closeSocket(command);
                closeSocket(events);
                probe.shutdownNow();
            }
        }

        byte[] exchange(int op, int... args) throws IOException {
            return exchangeData(op, null, args);
        }

        @Override public byte[] read(int address) throws IOException {
            return exchange(Z30Slots.GET, address, 0);
        }

        @Override public void write(int address, byte[] payload) throws IOException {
            exchangeData(Z30Slots.SET, payload, address, 0);
        }

        byte[] exchangeData(int op, byte[] outgoing, int... args) throws IOException {
            commandLock.lock();
            try {
                if (closed.get()) throw new IOException("相机已关闭连接");
                int tx = transaction++;
                ByteBuffer request = buffer(10 + args.length * 4).putInt(outgoing == null ? 1 : 2)
                        .putShort((short) op).putInt(tx);
                for (int arg : args) request.putInt(arg);
                send(command, REQUEST, request.array());
                if (outgoing != null) {
                    send(command, START_DATA, buffer(12).putInt(tx).putLong(outgoing.length).array());
                    send(command, END_DATA, buffer(4 + outgoing.length).putInt(tx).put(outgoing).array());
                }
                return receiveData(op, tx);
            } catch (PtpResponse error) {
                throw error;
            } catch (IOException error) {
                fail(error);
                throw error;
            } finally {
                commandLock.unlock();
            }
        }

        byte[] receiveData(int op, int tx) throws IOException {
            ByteArrayOutputStream result = null;
            long expected = -1;
            boolean ended = false;
            for (;;) {
                Packet packet = new Packet(commandIn);
                ByteBuffer fields = buffer(packet.data);
                if (packet.kind == RESPONSE && fields.remaining() >= 6) {
                    int code = fields.getShort() & 0xffff;
                    if (fields.getInt() != tx) throw new IOException("相机响应事务号不匹配");
                    if (code != OK) throw new PtpResponse(op, code);
                    if (result == null) return new byte[0];
                    if (!ended) throw new IOException("相机数据传输未完成");
                    return result.toByteArray();
                }
                if (fields.remaining() < 4 || fields.getInt() != tx) throw new IOException("相机数据事务号不匹配");
                if (packet.kind == START_DATA && result == null && fields.remaining() == 8) {
                    expected = fields.getLong();
                    if (expected < -1 || expected > MAX_DATA) throw new IOException("照片超出传输大小限制");
                    result = new ByteArrayOutputStream();
                } else if ((packet.kind == DATA || packet.kind == END_DATA) && result != null && !ended) {
                    int count = fields.remaining();
                    if (result.size() + count > (expected < 0 ? MAX_DATA : expected)) {
                        throw new IOException("相机数据长度异常");
                    }
                    result.write(packet.data, 4, count);
                    ended = packet.kind == END_DATA;
                    if (ended && expected >= 0 && result.size() != expected) throw new IOException("相机数据不完整");
                } else {
                    throw new IOException("相机数据顺序异常");
                }
            }
        }

        Photo info(int handle) throws IOException {
            return new Photo(handle, exchange(INFO, handle));
        }

        void collect(Set<Integer> handles, int format) throws IOException {
            byte[] data;
            try {
                data = exchange(HANDLES, -1, format, 0);
            } catch (PtpResponse error) {
                if (format == 0 || error.code != 0x2014) throw error;
                data = exchange(HANDLES, -1, 0, 0);
            }
            ByteBuffer list = buffer(data);
            if (data.length < 4 || 4L * list.getInt() != list.remaining()) {
                throw new IOException("照片句柄列表不完整");
            }
            while (list.hasRemaining()) handles.add(list.getInt());
        }

        List<Photo> list(String format, int limit, int offset) throws IOException {
            List<Photo> rows = offset == 0 ? null : albums.get(format);
            if (rows == null) {
                rows = scan(format);
                albums.put(format, rows);
            }
            int start = Math.min(offset, rows.size());
            return rows.subList(start, start + Math.min(limit, rows.size() - start));
        }

        List<Photo> scan(String format) throws IOException {
            Set<Integer> handles = new LinkedHashSet<>();
            collect(handles, format.equals("jpeg") ? FORMAT_JPEG : format.equals("raw") ? FORMAT_RAW : 0);
            // Some cameras assign NEF a vendor format instead of Undefined.
            if (format.equals("raw")) collect(handles, 0);
            List<Photo> rows = new ArrayList<>();
            for (int handle : handles) {
                try {
                    Photo photo = info(handle);
                    if (photo.isPhoto() && (format.equals("all") || photo.raw == format.equals("raw"))) rows.add(photo);
                } catch (PtpResponse error) {
                    if (error.code != 0x2009) throw error;
                }
            }
            Collections.sort(rows, (left, right) -> {
                int byDate = right.captureDate.compareTo(left.captureDate);
                return byDate != 0 ? byDate : Long.compare(right.handle & 0xffffffffL, left.handle & 0xffffffffL);
            });
            return rows;
        }

        byte[] optionalJpeg(int op, int... args) throws IOException {
            try {
                byte[] data = exchange(op, args);
                return isJpeg(data) ? data : null;
            } catch (PtpResponse ignored) {
                return null;
            }
        }

        byte[] thumbnail(int handle, boolean large) throws IOException {
            byte[] data = large ? optionalJpeg(NIKON_LARGE_THUMB, handle) : null;
            if (data == null) data = exchange(THUMB, handle);
            if (!isJpeg(data)) throw new IOException("相机未提供 JPEG 缩略图");
            return data;
        }
    }

    private static void send(Socket socket, int kind, byte[] data) throws IOException {
        byte[] packet = buffer(8 + data.length).putInt(8 + data.length).putInt(kind).put(data).array();
        socket.getOutputStream().write(packet);
    }

    private static void closeSocket(Socket socket) {
        if (socket == null) return;
        try {
            socket.close();
        } catch (IOException ignored) {
            // Socket close is best effort during teardown.
        }
    }
}
