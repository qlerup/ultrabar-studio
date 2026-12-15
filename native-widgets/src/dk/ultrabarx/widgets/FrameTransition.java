package dk.ultrabarx.widgets;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.SystemClock;
import org.json.JSONArray;
import org.json.JSONObject;

/** Composites two decoded images with the installed package's keyframes. */
final class FrameTransition {
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final RectF target = new RectF();
    private MotionTrack outgoing, incoming;
    private Bitmap previous;
    private long started;
    private int duration;

    private static MotionTrack track(JSONArray data, boolean smooth) {
        if (data == null || data.length() < 2 || data.length() > 12) return null;
        float[][] keys = new float[data.length()][5];
        for (int i = 0; i < keys.length; i++) {
            JSONArray row = data.optJSONArray(i);
            if (row == null || row.length() != 5) return null;
            for (int j = 0; j < 5; j++) {
                float v = (float)row.optDouble(j);
                if (!Float.isFinite(v) || Math.abs(v) > 4) return null;
                keys[i][j] = v;
            }
            if (i > 0 && keys[i][0] <= keys[i-1][0]) return null;
        }
        return new MotionTrack(keys, smooth);
    }

    void clear() {
        previous = null;
        outgoing = incoming = null;
    }

    void begin(Bitmap old, JSONObject effect) {
        clear();
        if (old == null || effect == null) return;
        duration = effect.optInt("durationMs");
        if (duration < 80 || duration > 3000) return;
        boolean smooth = "smooth".equals(effect.optString("easing"));
        incoming = track(effect.optJSONArray("incoming"), smooth);
        if (incoming == null) return;
        outgoing = track(effect.optJSONArray("outgoing"), smooth);
        previous = old;
        started = SystemClock.elapsedRealtime();
    }

    private void layer(Canvas canvas, Bitmap bitmap, int width, int height, MotionTrack track, float time) {
        if (track == null) {
            paint.setAlpha(255);
            target.set(0, 0, width, height);
        } else {
            track.sample(time);
            paint.setAlpha(Math.round(255 * track.alpha));
            float dx = (1 - track.scale) / 2;
            target.set((dx + track.x) * width, (dx + track.y) * height,
                       (1 - dx + track.x) * width, (1 - dx + track.y) * height);
        }
        canvas.drawBitmap(bitmap, null, target, paint);
    }

    boolean draw(Canvas canvas, Bitmap current, int width, int height) {
        if (previous != null) {
            float t = (SystemClock.elapsedRealtime() - started) / (float)duration;
            if (t < 1) {
                canvas.save();
                canvas.clipRect(0, 0, width, height);
                layer(canvas, previous, width, height, outgoing, t);
                layer(canvas, current, width, height, incoming, t);
                canvas.restore();
                return true;
            }
            clear();
        }
        layer(canvas, current, width, height, null, 1);
        return false;
    }
}
