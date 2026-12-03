package com.pictune.studio;

import android.app.Activity;
import android.content.ContentValues;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.ImageDecoder;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.IOException;
import java.io.ByteArrayOutputStream;
import java.io.FileInputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;

@CapacitorPlugin(name = "PhotoExport")
public class PhotoExport extends Plugin {
    @PluginMethod public void decodeHeic(PluginCall call) {
        if (Build.VERSION.SDK_INT < 28) {
            call.reject("HEIC 解码需要 Android 9 或更高版本");
            return;
        }
        try {
            byte[] data = Base64.decode(call.getString("data", ""), Base64.DEFAULT);
            int edge = Math.max(0, call.getInt("maxEdge", 192));
            ImageDecoder.Source source = ImageDecoder.createSource(ByteBuffer.wrap(data));
            Bitmap bitmap = ImageDecoder.decodeBitmap(source, (decoder, info, src) -> {
                float scale = edge > 0 ? Math.min(1f, (float) edge /
                        Math.max(info.getSize().getWidth(), info.getSize().getHeight())) : 1f;
                decoder.setTargetSize(Math.max(1, Math.round(info.getSize().getWidth() * scale)),
                        Math.max(1, Math.round(info.getSize().getHeight() * scale)));
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
            });
            try {
                ByteArrayOutputStream output = new ByteArrayOutputStream();
                if (!bitmap.compress(Bitmap.CompressFormat.JPEG, 96, output)) throw new IOException("HEIC 转换失败");
                call.resolve(new JSObject().put("data", Base64.encodeToString(output.toByteArray(), Base64.NO_WRAP)));
            } finally {
                bitmap.recycle();
            }
        } catch (IOException | RuntimeException error) {
            call.reject("此设备无法解码该 HEIC 文件", error);
        }
    }

    @PluginMethod public void save(PluginCall call) {
        String mime = call.getString("mime", "application/octet-stream");
        String name = call.getString("name", "PicTune.jpg");
        if (Build.VERSION.SDK_INT < 29) {
            Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(mime).putExtra(Intent.EXTRA_TITLE, name);
            startActivityForResult(call, intent, "documentChosen");
            return;
        }
        boolean image = mime.startsWith("image/");
        Uri collection = image ? MediaStore.Images.Media.EXTERNAL_CONTENT_URI : MediaStore.Downloads.EXTERNAL_CONTENT_URI;
        ContentValues values = new ContentValues();
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        values.put(MediaStore.MediaColumns.RELATIVE_PATH, (image ? Environment.DIRECTORY_PICTURES : Environment.DIRECTORY_DOWNLOADS) + "/PicTune");
        values.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri uri = null;
        try {
            uri = getContext().getContentResolver().insert(collection, values);
            write(uri, call);
            values.clear();
            values.put(MediaStore.MediaColumns.IS_PENDING, 0);
            getContext().getContentResolver().update(uri, values, null, null);
            call.resolve();
        } catch (Exception e) {
            if (uri != null) getContext().getContentResolver().delete(uri, null, null);
            call.reject("无法保存文件", e);
        }
    }

    @ActivityCallback private void documentChosen(PluginCall call, ActivityResult result) {
        if (call == null) return;
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null) {
            call.reject("已取消保存");
            return;
        }
        try {
            write(result.getData().getData(), call);
            call.resolve();
        } catch (Exception e) { call.reject("无法保存文件", e); }
    }

    private void write(Uri uri, PluginCall call) throws IOException {
        if (uri == null) throw new IOException("未取得保存位置");
        try (OutputStream output = getContext().getContentResolver().openOutputStream(uri)) {
            if (output == null) throw new IOException("无法写入");
            String source = call.getString("uri");
            if (source == null) {
                output.write(Base64.decode(call.getString("data", ""), Base64.DEFAULT));
                return;
            }
            try (FileInputStream input = new FileInputStream(NikonPtpUsb.cachedPhoto(getContext(), source))) {
                byte[] buffer = new byte[64 * 1024];
                for (int count; (count = input.read(buffer)) != -1;) output.write(buffer, 0, count);
            }
        }
    }
}
