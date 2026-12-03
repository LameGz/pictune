package com.pictune.studio;

import android.util.Base64;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.PluginCall;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** Shared validation, persistence and readback for the two Z30 transports. */
final class Z30Slots {
    static final int GET = 0x90CC, SET = 0x90CD;
    private static final String BACKUP = "backup_C[1-9]_\\d+\\.bin";

    interface Transport {
        byte[] read(int address) throws IOException;
        void write(int address, byte[] payload) throws IOException;
    }

    static class CameraError extends IOException {
        CameraError(String message) { super(message); }
    }

    private final File folder;
    Z30Slots(File folder) { this.folder = folder; }

    static int slot(PluginCall call) throws IOException {
        Integer value = call.getInt("slot");
        if (value == null || value < 1 || value > 9) throw new IOException("槽位必须为 C1–C9");
        return value;
    }

    static byte[] input(PluginCall call) throws IOException {
        slot(call);
        byte[] payload = decode(call.getString("payloadBase64", ""));
        validate(payload);
        return payload;
    }

    private static byte[] decode(String text) throws IOException {
        if (text.length() > 824) throw new IOException("Z30 载荷大小无效");
        try { return Base64.decode(text, Base64.DEFAULT); }
        catch (IllegalArgumentException error) { throw new IOException("Z30 载荷 Base64 无效", error); }
    }

    private static void validate(byte[] data) throws IOException {
        if (data.length != 614 || data[0] != 2 || data[1] != 0)
            throw new IOException("需要 02 00 版本的 614 字节曲线配方");
        boolean padding = false, visible = false;
        for (int i = 2; i < 22; i++) {
            int ch = data[i] & 255;
            if (ch == 0) { padding = true; continue; }
            if (padding || ch < 32 || ch > 126)
                throw new IOException("机身名称须为 1–19 个可打印 ASCII 字符，末尾为 NUL");
            visible |= ch != 32;
        }
        if (!visible || !padding) throw new IOException("机身名称须为 1–19 个可打印 ASCII 字符，末尾为 NUL");
    }

    private static JSObject describe(int slot, byte[] data) {
        int status = data.length >= 2 ? ((data[1] & 255) << 8) | (data[0] & 255) : -1;
        String state = "unknown", name = "";
        if (data.length == 0 || data.length == 36 && status == 0) state = "empty";
        if (data.length == 36 && status == 1) state = "params";
        if (data.length == 614 && status == 2) state = "curve";
        if (state.equals("params") || state.equals("curve")) {
            int end = 2;
            while (end < 22 && data[end] != 0) end++;
            name = new String(data, 2, end - 2, StandardCharsets.US_ASCII);
        }
        JSObject row = new JSObject().put("slot", slot).put("state", state).put("name", name)
                .put("length", data.length).put("status", status)
                .put("payloadBase64", Base64.encodeToString(data, Base64.NO_WRAP));
        if (state.equals("params")) {
            JSArray params = new JSArray();
            for (int i = 0x1b; i < 0x21; i++) params.put((int) data[i]);
            row.put("raw_params", params);
        }
        return row;
    }

    JSObject read(Transport camera, JSArray log) throws IOException {
        JSArray rows = new JSArray();
        for (int slot = 1; slot <= 9; slot++) {
            try {
                byte[] data = camera.read(0xc8 + slot);
                rows.put(describe(slot, data));
                log.put("C" + slot + " 读回 " + data.length + " 字节");
            } catch (CameraError error) {
                rows.put(new JSObject().put("slot", slot).put("state", "error").put("name", "")
                        .put("length", 0).put("error", error.getMessage()));
                log.put("C" + slot + " " + error.getMessage());
            }
        }
        return new JSObject().put("slots", rows).put("log", log);
    }

    JSObject write(Transport camera, PluginCall call, byte[] payload, JSArray log) throws IOException {
        int slot = slot(call), address = 0xc8 + slot;
        String expected = call.getString("expectedBase64");
        byte[] expectedBytes = expected == null ? null : decode(expected);
        byte[] old = camera.read(address);
        log.put("C" + slot + " 读回 " + old.length + " 字节");
        JSObject existing = describe(slot, old);
        String state = existing.getString("state");
        if ("unknown".equals(state)) throw new IOException("槽位数据格式未知，无法安全覆盖");
        if (!"empty".equals(state) && (!call.getBoolean("force", false)
                || expectedBytes != null && !Arrays.equals(expectedBytes, old)))
            return new JSObject().put("ok", false).put("slotOccupied", existing).put("log", log);
        if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("无法创建 Z30 备份目录");
        long stamp = System.currentTimeMillis();
        File backup = new File(folder, "backup_C" + slot + "_" + stamp + ".bin");
        while (!backup.createNewFile()) backup = new File(folder, "backup_C" + slot + "_" + (++stamp) + ".bin");
        try (FileOutputStream stream = new FileOutputStream(backup)) {
            stream.write(old);
            stream.getFD().sync();
        } catch (IOException error) {
            backup.delete();
            throw error;
        }
        log.put("已备份 " + backup.getName());
        try {
            camera.write(address, payload);
            log.put("相机已应答写入");
            byte[] actual = camera.read(address);
            if (!Arrays.equals(payload, actual)) throw new IOException("读回不一致（" + actual.length + " 字节）");
        } catch (IOException error) {
            throw new IOException("C" + slot + " 写入未通过校验，备份 " + backup.getName() + "。"
                    + error.getMessage(), error);
        }
        log.put("读回 614 字节逐字节一致");
        return new JSObject().put("ok", true).put("verified", true).put("slot", slot)
                .put("backupFile", backup.getName()).put("log", log);
    }

    JSObject listBackups() throws IOException {
        File[] files = folder.listFiles((dir, name) -> name.matches(BACKUP));
        JSArray records = new JSArray();
        if (files != null) {
            Arrays.sort(files, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
            for (File file : files) {
                int slot = file.getName().charAt(8) - '0';
                records.put(describe(slot, readBackup(file)).put("backupFile", file.getName()));
            }
        }
        return new JSObject().put("backups", records);
    }

    byte[] loadBackup(PluginCall call) throws IOException {
        slot(call);
        String name = call.getString("backupFile", "");
        if (!name.matches(BACKUP)) throw new IOException("备份文件名无效");
        byte[] data = readBackup(new File(folder, name));
        if (data.length != 614) throw new IOException("该备份是空槽或 36 字节仅参数数据，Z30 完整曲线写入需要 614 字节");
        validate(data);
        return data;
    }

    private static byte[] readBackup(File file) throws IOException {
        long size = file.length();
        if (size != 0 && size != 36 && size != 614) throw new IOException("Z30 备份文件大小无效");
        byte[] data = new byte[(int) size];
        try (FileInputStream stream = new FileInputStream(file)) {
            int offset = 0;
            while (offset < data.length) {
                int count = stream.read(data, offset, data.length - offset);
                if (count < 0) throw new IOException("Z30 备份文件不完整");
                offset += count;
            }
        }
        return data;
    }
}
