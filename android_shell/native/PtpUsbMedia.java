package com.pictune.studio;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/** USB transport framing and PTP media datasets, independent of the Android USB driver. */
final class PtpUsbMedia {
    static final int DATA = 2, RESPONSE = 3, EVENT = 4, OK = 0x2001;
    static final int STORAGE_IDS = 0x1004, HANDLES = 0x1007, INFO = 0x1008;
    static final int OBJECT = 0x1009, THUMB = 0x100a, LARGE_THUMB = 0x90c4;
    static final int BLOCK_BYTES = 16 * 1024, HEADER_BYTES = 12;
    static final long UNKNOWN_SIZE = -1;

    interface BulkIn { int read(byte[] buffer, long deadline) throws IOException; }
    interface Progress { void update(long bytes); }

    static final class Header {
        final long bytes;
        final int type, code, transaction;

        Header(byte[] input) throws IOException {
            ByteBuffer header = little(input);
            long length = header.getInt() & 0xffffffffL;
            if (length < HEADER_BYTES) throw new IOException("USB PTP 数据长度异常");
            bytes = length - HEADER_BYTES;
            type = header.getShort() & 0xffff;
            code = header.getShort() & 0xffff;
            transaction = header.getInt();
        }
    }

    static final class Rejected extends IOException {
        final int code;

        Rejected(int operation, int code) {
            super(String.format(Locale.ROOT, "相机指令 0x%04X 返回 0x%04X", operation, code));
            this.code = code;
        }
    }

    static final class Reader {
        private final BulkIn input;
        private final byte[] block = new byte[BLOCK_BYTES];
        private int offset, end;

        Reader(BulkIn input) { this.input = input; }

        private int available(long deadline) throws IOException {
            if (offset == end) {
                int count = input.read(block, deadline);
                if (count <= 0 || count > block.length) throw new IOException("USB PTP 数据未读完整");
                offset = 0;
                end = count;
            }
            return end - offset;
        }

        Header header(long deadline) throws IOException {
            return new Header(bytes(HEADER_BYTES, deadline));
        }

        byte[] bytes(int length, long deadline) throws IOException {
            byte[] data = new byte[length];
            for (int at = 0; at < length;) {
                int count = Math.min(available(deadline), length - at);
                System.arraycopy(block, offset, data, at, count);
                at += count;
                offset += count;
            }
            return data;
        }

        private void copy(long length, OutputStream output, Progress progress) throws IOException {
            for (long written = 0; written < length;) {
                int count = Math.min(available(Long.MAX_VALUE), (int) Math.min(BLOCK_BYTES, length - written));
                output.write(block, offset, count);
                offset += count;
                written += count;
                if (progress != null) progress.update(written);
            }
        }

        long data(int operation, int transaction, long limit, long expected, OutputStream output,
                  Progress progress) throws IOException {
            long received = UNKNOWN_SIZE;
            for (;;) {
                Header current = header(Long.MAX_VALUE);
                if (current.type == EVENT) {
                    skipParameters(current);
                    continue;
                }
                if (current.transaction != transaction) throw new IOException("USB PTP 事务号不匹配");
                if (current.type == RESPONSE) {
                    skipParameters(current);
                    if (current.code != OK) throw new Rejected(operation, current.code);
                    if (received == UNKNOWN_SIZE) throw new IOException("USB PTP 响应缺少媒体数据");
                    return received;
                }
                if (current.type != DATA || current.code != operation || received != UNKNOWN_SIZE)
                    throw new IOException("USB PTP 媒体数据阶段不匹配");
                if (current.bytes > limit || (expected != UNKNOWN_SIZE && current.bytes != expected))
                    throw new IOException("USB PTP 媒体长度与预期不一致");
                copy(current.bytes, output, progress);
                received = current.bytes;
            }
        }

        byte[] data(int operation, int transaction, int limit) throws IOException {
            ByteArrayOutputStream output = new ByteArrayOutputStream();
            data(operation, transaction, limit, UNKNOWN_SIZE, output, null);
            return output.toByteArray();
        }

        private void skipParameters(Header header) throws IOException {
            if (header.bytes > 20 || header.bytes % 4 != 0) throw new IOException("USB PTP 响应参数长度异常");
            bytes((int) header.bytes, Long.MAX_VALUE);
        }
    }

    static int[] ids(byte[] data) throws IOException {
        if (data.length < 4) throw new IOException("USB PTP 列表不完整");
        ByteBuffer fields = little(data);
        int count = fields.getInt();
        if (count * 4L != fields.remaining()) throw new IOException("USB PTP 列表长度异常");
        int[] values = new int[count];
        for (int i = 0; i < count; i++) values[i] = fields.getInt();
        return values;
    }

    static final class Photo {
        final int handle, storage, format;
        final long size, width, height;
        final String filename, captureDate;
        final boolean raw;

        Photo(int handle, byte[] data) throws IOException {
            if (data.length < 54) throw new IOException("ObjectInfo 数据不完整");
            ByteBuffer info = little(data);
            this.handle = handle;
            storage = info.getInt(0);
            format = info.getShort(4) & 0xffff;
            size = info.getInt(8) & 0xffffffffL;
            width = info.getInt(26) & 0xffffffffL;
            height = info.getInt(30) & 0xffffffffL;
            info.position(52);
            filename = string(info);
            captureDate = isoDate(string(info));
            raw = filename.toLowerCase(Locale.ROOT).endsWith(".nef");
        }

        boolean isPhoto() {
            String name = filename.toLowerCase(Locale.ROOT);
            return format != 0x3001 && (raw || format == 0x3801
                    || name.endsWith(".jpg") || name.endsWith(".jpeg"));
        }

        String mime() { return raw ? "image/x-nikon-nef" : "image/jpeg"; }
    }

    static boolean jpeg(byte[] data) {
        return data.length >= 3 && data[0] == -1 && data[1] == -40 && data[2] == -1;
    }

    private static String string(ByteBuffer info) throws IOException {
        if (!info.hasRemaining()) throw new IOException("ObjectInfo 缺少字符串");
        int length = (info.get() & 0xff) * 2;
        if (length > info.remaining()) throw new IOException("ObjectInfo 字符串不完整");
        byte[] bytes = new byte[length];
        info.get(bytes);
        String value = new String(bytes, StandardCharsets.UTF_16LE);
        return value.endsWith("\0") ? value.substring(0, value.length() - 1) : value;
    }

    private static String isoDate(String date) {
        if (!date.matches("[0-9]{8}T[0-9]{6}(\\.[0-9]+)?(Z|[+-][0-9]{4})?")) return "";
        String time = date.substring(0, 4) + "-" + date.substring(4, 6) + "-" + date.substring(6, 11)
                + ":" + date.substring(11, 13) + ":" + date.substring(13, 15);
        int fraction = 15;
        while (fraction < date.length() && (date.charAt(fraction) == '.' || Character.isDigit(date.charAt(fraction))))
            fraction++;
        return time + date.substring(15, fraction);
    }

    private static ByteBuffer little(byte[] data) {
        return ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN);
    }
}
