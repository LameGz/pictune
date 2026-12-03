package com.pictune.studio;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

public final class PtpUsbMediaHarness {
    private static ByteBuffer little(int length) {
        return ByteBuffer.allocate(length).order(ByteOrder.LITTLE_ENDIAN);
    }

    private static byte[] packet(int type, int code, int transaction, byte[] data) {
        return little(12 + data.length).putInt(12 + data.length).putShort((short) type)
                .putShort((short) code).putInt(transaction).put(data).array();
    }

    private static byte[] join(byte[]... parts) throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        for (byte[] part : parts) bytes.write(part);
        return bytes.toByteArray();
    }

    private static PtpUsbMedia.Reader reader(byte[] bytes) {
        int[] reads = { 0 }, cursor = { 0 };
        return new PtpUsbMedia.Reader((buffer, deadline) -> {
            int[] fragments = { 5, 3, 39, 512, 16384, 2, 3277 };
            int length = Math.min(bytes.length - cursor[0], fragments[reads[0]++ % fragments.length]);
            System.arraycopy(bytes, cursor[0], buffer, 0, length);
            cursor[0] += length;
            return length;
        });
    }

    private static void check(boolean condition) {
        if (!condition) throw new AssertionError("PTP media assertion failed");
    }

    private static void mediaDatasets() throws Exception {
        byte[] ids = little(4 + 2048 * 4).putInt(2048).putInt(0x87654321).array();
        byte[] event = packet(4, 0x4002, 0, little(4).putInt(7).array());
        byte[] success = packet(3, 0x2001, 14, new byte[0]);
        PtpUsbMedia.Reader camera = reader(join(event, packet(2, PtpUsbMedia.HANDLES, 14, ids), success));
        int[] handles = PtpUsbMedia.ids(camera.data(PtpUsbMedia.HANDLES, 14, 12000));
        check(handles.length == 2048 && handles[0] == 0x87654321);
        byte[] storageIds = little(8).putInt(1).putInt(0x10001).array();
        check(PtpUsbMedia.ids(storageIds)[0] == 0x10001);
        check(PtpUsbMedia.OBJECT == 0x1009 && PtpUsbMedia.INFO == 0x1008);

        byte[] name = "DSC_0001.NEF\0".getBytes(StandardCharsets.UTF_16LE);
        byte[] date = "20261203T120154.24Z\0".getBytes(StandardCharsets.UTF_16LE);
        ByteBuffer info = little(54 + name.length + date.length);
        info.putInt(0, 0x10001).putShort(4, (short) 0x3000).putInt(8, 25_000_000)
                .putInt(26, 5568).putInt(30, 3712);
        info.position(52);
        info.put((byte) (name.length / 2)).put(name).put((byte) (date.length / 2)).put(date);
        PtpUsbMedia.Photo photo = new PtpUsbMedia.Photo(handles[0], info.array());
        check(photo.raw && photo.isPhoto() && photo.filename.equals("DSC_0001.NEF"));
        check(photo.width == 5568 && photo.height == 3712 && photo.size == 25_000_000 && photo.format == 0x3000);
        check(photo.captureDate.equals("2026-12-03T12:01:54.24"));

        byte[] thumb = new byte[68_991];
        thumb[0] = -1;
        thumb[1] = -40;
        thumb[2] = -1;
        camera = reader(join(packet(3, 0x2005, 13, new byte[0]),
                packet(2, PtpUsbMedia.THUMB, 14, thumb), success));
        try {
            camera.data(PtpUsbMedia.LARGE_THUMB, 13, 100_000);
            throw new AssertionError("Unsupported preview must return a PTP error");
        } catch (PtpUsbMedia.Rejected error) {
            check(error.code == 0x2005);
        }
        byte[] actual = camera.data(PtpUsbMedia.THUMB, 14, 100_000);
        check(PtpUsbMedia.jpeg(actual) && Arrays.equals(actual, thumb));
    }

    private static void stream() throws Exception {
        byte[] raw = new byte[25_000_000];
        raw[0] = 73;
        raw[raw.length - 1] = 42;
        byte[] frame = packet(2, PtpUsbMedia.OBJECT, -12, raw);
        byte[] completed = packet(3, 0x2001, -12, new byte[0]);
        StreamingSink sink = new StreamingSink(raw);
        long[] previous = { 0 };
        PtpUsbMedia.Reader camera = reader(join(frame, completed));
        check(camera.data(PtpUsbMedia.OBJECT, -12, raw.length, raw.length, sink, bytes -> {
            check(bytes > previous[0] && bytes == sink.written);
            previous[0] = bytes;
        }) == raw.length);
        check(sink.written == raw.length && previous[0] == raw.length && sink.largest <= PtpUsbMedia.BLOCK_BYTES);

        fails(frame, raw.length, "未读完整");
        fails(join(frame, packet(3, 0x2002, -12, new byte[0])), raw.length, "0x2002");
        fails(join(frame, packet(3, 0x2001, 3, new byte[0])), raw.length, "事务号");
        fails(join(frame, completed), raw.length - 1, "长度");
        fails(completed, raw.length, "缺少媒体数据");
    }

    private static void fails(byte[] frame, long expected, String message) throws Exception {
        try {
            reader(frame).data(PtpUsbMedia.OBJECT, -12, expected, expected, OutputStream.nullOutputStream(), null);
            throw new AssertionError("Corrupt or rejected transfer must fail");
        } catch (IOException error) {
            check(error.getMessage().contains(message));
        }
    }

    private static final class StreamingSink extends OutputStream {
        final byte[] expected;
        int written, largest;

        StreamingSink(byte[] expected) { this.expected = expected; }

        @Override public void write(int value) { throw new AssertionError("Single byte write"); }

        @Override public void write(byte[] data, int offset, int count) {
            check(Arrays.equals(data, offset, offset + count, expected, written, written + count));
            largest = Math.max(largest, count);
            written += count;
        }
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("datasets")) mediaDatasets();
        else if (args[0].equals("stream")) stream();
        else throw new AssertionError(args[0]);
    }
}
