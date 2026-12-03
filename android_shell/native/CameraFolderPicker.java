package com.pictune.studio;

import android.app.Activity;
import android.content.ContentResolver;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Point;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.util.Base64;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;

@CapacitorPlugin(name = "CameraFolderPicker")
public class CameraFolderPicker extends Plugin {
    private static final String[] COLUMNS = { Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
        Document.COLUMN_MIME_TYPE, Document.COLUMN_LAST_MODIFIED, Document.COLUMN_SIZE };
    private volatile Set<String> selected = new HashSet<>();

    @PluginMethod public void pick(PluginCall call) {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivityForResult(call, intent, "chosen");
    }

    @ActivityCallback private void chosen(PluginCall call, ActivityResult result) {
        if (call == null) return;
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null) {
            call.reject("已取消选择"); return;
        }
        Uri tree = result.getData().getData();
        bridge.execute(() -> {
            try {
                ContentResolver resolver = getContext().getContentResolver();
                ArrayDeque<String> dirs = new ArrayDeque<>();
                dirs.add(DocumentsContract.getTreeDocumentId(tree));
                Set<String> allowed = new HashSet<>();
                JSArray files = new JSArray();
                while (!dirs.isEmpty()) {
                    String parent = dirs.removeFirst();
                    Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, parent);
                    try (Cursor cursor = resolver.query(children, COLUMNS, null, null, null)) {
                        if (cursor == null) throw new IOException("无法读取目录");
                        while (cursor.moveToNext()) {
                            String id = cursor.getString(0), name = cursor.getString(1), mime = cursor.getString(2);
                            if (Document.MIME_TYPE_DIR.equals(mime)) { dirs.addLast(id); continue; }
                            if (name == null || !name.toLowerCase(Locale.ROOT)
                                    .matches(".*\\.(jpe?g|png|webp|avif|heic|heif|nef|nrw)")) continue;
                            Uri uri = DocumentsContract.buildDocumentUriUsingTree(tree, id);
                            JSObject item = new JSObject();
                            item.put("uri", uri.toString()); item.put("name", name); item.put("mime", mime);
                            item.put("folder", parent);
                            item.put("modified", cursor.getLong(3)); item.put("size", cursor.getLong(4));
                            if (Build.VERSION.SDK_INT >= 24) item.put("captureDate", captureDate(resolver, uri));
                            allowed.add(uri.toString()); files.put(item);
                        }
                    }
                }
                selected = allowed;
                JSObject data = new JSObject(); data.put("files", files); call.resolve(data);
            } catch (Exception e) { call.reject("无法读取读卡器目录", e); }
        });
    }

    @android.annotation.TargetApi(24)
    private static String captureDate(ContentResolver resolver, Uri uri) {
        try (InputStream input = resolver.openInputStream(uri)) {
            if (input == null) return "";
            String date = new ExifInterface(input).getAttribute(ExifInterface.TAG_DATETIME_ORIGINAL);
            return date == null ? "" : date;
        } catch (IOException | RuntimeException ignored) {
            return ""; // Some SAF providers or encodings only expose a filesystem timestamp.
        }
    }

    private Uri chosenUri(PluginCall call) throws IOException {
        String value = call.getString("uri");
        if (!selected.contains(value)) throw new IOException("请重新选择照片目录");
        return Uri.parse(value);
    }

    @PluginMethod public void read(PluginCall call) {
        try (InputStream in = getContext().getContentResolver().openInputStream(chosenUri(call));
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            if (in == null) throw new IOException("照片不可用");
            byte[] buffer = new byte[65536]; int count;
            while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
            resolveBytes(call, out);
        } catch (Exception e) { call.reject("无法读取照片", e); }
    }

    @PluginMethod public void thumbnail(PluginCall call) {
        try {
            Uri uri = chosenUri(call);
            ContentResolver resolver = getContext().getContentResolver();
            Bitmap bitmap;
            try {
                bitmap = DocumentsContract.getDocumentThumbnail(resolver, uri, new Point(192,192), null);
            } catch (Exception unsupported) { bitmap = null; }
            if (bitmap == null) {
                BitmapFactory.Options opts = new BitmapFactory.Options();
                opts.inJustDecodeBounds = true;
                try (InputStream in = resolver.openInputStream(uri)) { BitmapFactory.decodeStream(in, null, opts); }
                opts.inSampleSize = 1;
                while (Math.max(opts.outWidth, opts.outHeight) / opts.inSampleSize > 384) opts.inSampleSize *= 2;
                opts.inJustDecodeBounds = false;
                try (InputStream in = resolver.openInputStream(uri)) { bitmap = BitmapFactory.decodeStream(in, null, opts); }
            }
            if (bitmap == null) throw new IOException("无法解码缩略图");
            try (ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                bitmap.compress(Bitmap.CompressFormat.JPEG, 76, out); resolveBytes(call, out);
            } finally { bitmap.recycle(); }
        } catch (Exception e) { call.reject("缩略图不可用", e); }
    }

    private void resolveBytes(PluginCall call, ByteArrayOutputStream out) {
        JSObject result = new JSObject();
        result.put("data", Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP));
        call.resolve(result);
    }
}
