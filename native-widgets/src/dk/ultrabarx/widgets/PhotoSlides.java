package dk.ultrabarx.widgets;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.SystemClock;
import android.view.View;
import org.json.JSONObject;

/** A local album, drawn in view coordinates for both card sizes. */
final class PhotoSlides {
    private static final long INTERVAL = 6000L;
    private static final String DIRECTORY = "/sdcard/Android/data/com.ultrabar.launch/files/studio-icons/";
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final RectF target = new RectF();
    private String album;
    private String[] photos;
    private int index;
    private Bitmap current;
    private long started;

    void draw(View view, Canvas canvas, JSONObject settings) {
        String selection = settings == null ? "" : settings.optString("photos", "");
        long now = SystemClock.elapsedRealtime();
        if (!selection.equals(album)) {
            album = selection;
            photos = selection.isEmpty() ? new String[0] : selection.split(",");
            index = -1;
            current = null;
            started = now;
        }
        canvas.drawColor(Color.BLACK);
        if (photos.length == 0) return;
        long elapsed = now - started;
        int next = (int) ((elapsed / INTERVAL) % photos.length);
        if (next != index) {
            index = next;
            String photo = photos[index];
            current = photo.matches("[a-f0-9]{64}") ? BitmapFactory.decodeFile(DIRECTORY + photo + ".png") : null;
        }
        if (current != null) {
            float scale = Math.max((float) view.getWidth() / current.getWidth(),
                                   (float) view.getHeight() / current.getHeight());
            float width = current.getWidth() * scale, height = current.getHeight() * scale;
            float left = (view.getWidth() - width) / 2, top = (view.getHeight() - height) / 2;
            target.set(left, top, left + width, top + height);
            canvas.drawBitmap(current, null, target, paint);
        }
        if (photos.length > 1) view.postInvalidateDelayed(INTERVAL - elapsed % INTERVAL);
    }
}
