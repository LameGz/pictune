package com.pictune.studio;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.util.Base64;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import org.json.JSONArray;
import org.json.JSONObject;

/** MP4 support for WebViews which expose VideoEncoder but cannot record an MP4.
 * Only receives in-memory AVC samples, never a caller-selected filesystem path. */
@CapacitorPlugin(name = "MotionMuxer")
public final class MotionMuxer extends Plugin {
    private static final int LIMIT = 24 * 1024 * 1024;

    private static byte[] decode(String text) throws IOException {
        if (text.length() > LIMIT * 4 / 3) throw new IOException("实况视频过大");
        return Base64.decode(text, Base64.DEFAULT);
    }

    // MediaMuxer expects start codes, whereas the WebCodecs "avc" output uses length prefixes.
    private static ByteBuffer parameterSet(ByteBuffer config) throws IOException {
        int size = config.getShort() & 0xffff;
        if (size == 0 || size > config.remaining()) throw new IOException("AVC 参数损坏");
        byte[] set = new byte[4 + size];
        set[3] = 1;
        config.get(set, 4, size);
        return ByteBuffer.wrap(set);
    }

    private static MediaFormat format(PluginCall call) throws IOException {
        int w = call.getInt("width", 0), h = call.getInt("height", 0);
        if (w < 2 || h < 2 || w > 1920 || h > 1920) throw new IOException("视频尺寸无效");
        MediaFormat video = MediaFormat.createVideoFormat("video/avc", w, h);
        ByteBuffer config = ByteBuffer.wrap(decode(call.getString("config", "")));
        if (config.remaining() < 8 || config.get(0) != 1 || (config.get(4) & 3) != 3 ||
                (config.get(5) & 31) != 1) throw new IOException("不支持该 AVC 配置");
        config.position(6);
        video.setByteBuffer("csd-0", parameterSet(config));
        if (config.get() != 1) throw new IOException("缺少 AVC PPS");
        video.setByteBuffer("csd-1", parameterSet(config));
        video.setInteger(MediaFormat.KEY_FRAME_RATE, 24);
        return video;
    }

    private static int audioTrack(MediaExtractor audio, MediaMuxer muxer) {
        for (int i = 0; i < audio.getTrackCount(); i++) {
            MediaFormat f = audio.getTrackFormat(i);
            if ("audio/mp4a-latm".equals(f.getString(MediaFormat.KEY_MIME))) {
                audio.selectTrack(i);
                // AAC priming packets can have a negative timestamp. Only the
                // track index identifies end-of-stream reliably in that case.
                while (audio.getSampleTrackIndex() >= 0 && audio.getSampleTime() < 0) {
                    if (!audio.advance()) return -1;
                }
                if (audio.getSampleTrackIndex() < 0) return -1;
                return muxer.addTrack(f);
            }
        }
        return -1;
    }

    private static void copyAudio(MediaExtractor audio, MediaMuxer muxer, int track, long end) {
        ByteBuffer data = ByteBuffer.allocateDirect(256 * 1024);
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        long start = audio.getSampleTime();
        while (audio.getSampleTrackIndex() >= 0 && audio.getSampleTime() - start < end) {
            data.clear();
            int n = audio.readSampleData(data, 0);
            if (n <= 0) break;
            info.set(0, n, audio.getSampleTime() - start, MediaCodec.BUFFER_FLAG_KEY_FRAME);
            muxer.writeSampleData(track, data, info);
            if (!audio.advance()) break;
        }
    }

    private static void write(PluginCall call, File output, MediaExtractor audio) throws Exception {
        JSONArray frames = call.getArray("frames");
        if (frames == null || frames.length() < 1 || frames.length() > 72)
            throw new IOException("实况视频帧数无效");
        MediaMuxer muxer = new MediaMuxer(output.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
        try {
            int video = muxer.addTrack(format(call));
            int sound = audio == null ? -1 : audioTrack(audio, muxer);
            muxer.start();
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            long lastTime = -1;
            int total = 0;
            for (int i = 0; i < frames.length(); i++) {
                JSONObject frame = frames.getJSONObject(i);
                byte[] data = decode(frame.getString("data"));
                total += data.length;
                long time = frame.getLong("time");
                if (time <= lastTime || time > 3000000 || data.length < 5 || total > LIMIT)
                    throw new IOException("视频帧数据无效");
                lastTime = time;
                ByteBuffer sample = ByteBuffer.wrap(data);
                for (int at = 0; at < data.length;) {
                    int n = sample.getInt(at);
                    if (n < 1 || n > data.length - at - 4) throw new IOException("视频帧长度无效");
                    sample.putInt(at, 1);
                    at += 4 + n;
                }
                info.set(0, data.length, time, frame.getBoolean("key") ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0);
                muxer.writeSampleData(video, sample, info);
            }
            if (sound >= 0) copyAudio(audio, muxer, sound, lastTime + 1000000 / 24);
            muxer.stop();
        } finally {
            muxer.release();
        }
    }

    @PluginMethod public void mux(PluginCall call) {
        File result = null, sound = null;
        MediaExtractor audio = null;
        try {
            File cache = getContext().getCacheDir();
            result = File.createTempFile("pt-motion-", ".mp4", cache);
            String original = call.getString("audio", "");
            if (!original.isEmpty()) {
                sound = File.createTempFile("pt-audio-", ".mp4", cache);
                try (FileOutputStream out = new FileOutputStream(sound)) {
                    out.write(decode(original));
                }
                audio = new MediaExtractor();
                audio.setDataSource(sound.getPath());
            }
            write(call, result, audio);
            if (result.length() == 0 || result.length() > LIMIT) throw new IOException("实况视频大小无效");
            byte[] data = new byte[(int) result.length()];
            try (java.io.DataInputStream input = new java.io.DataInputStream(new FileInputStream(result))) {
                input.readFully(data);
            }
            call.resolve(new JSObject().put("data", Base64.encodeToString(data, Base64.NO_WRAP)));
        } catch (Exception error) {
            call.reject("实况封装失败，请检查视频格式或关闭实况导出", error);
        } finally {
            if (audio != null) audio.release();
            if (sound != null) sound.delete();
            if (result != null) result.delete();
        }
    }
}
