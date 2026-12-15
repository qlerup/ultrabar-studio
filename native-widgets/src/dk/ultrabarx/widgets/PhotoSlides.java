package dk.ultrabarx.widgets;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.os.SystemClock;
import android.util.Base64;
import android.view.View;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.WeakHashMap;

/** Live views share four compressed RAM slots. No album files are written on Core. */
public final class PhotoSlides {
    private static final long LEGACY_INTERVAL = 6000L;
    private static final HashMap<String,byte[]> cache = new HashMap<>();
    private static final WeakHashMap<PhotoSlides,Long> visible = new WeakHashMap<>();
    private final FrameTransition transition = new FrameTransition();
    private String album;
    private String[] photos = {};
    private int index;
    private Bitmap current;
    private long nextAt;

    public static synchronized String request() throws JSONException {
        long now = SystemClock.elapsedRealtime();
        ArrayList<PhotoSlides> active = new ArrayList<>();
        for (PhotoSlides slide : visible.keySet()) {
            Long seen = visible.get(slide);
            if (seen != null && now - seen < 4500 && slide.photos.length > 0) active.add(slide);
        }
        // Give visible cards their current frame before spending slots on lookahead.
        LinkedHashSet<String> keep = new LinkedHashSet<>();
        int first = active.isEmpty() ? 0 : (int)((now / 2000) % active.size());
        for (int offset : new int[]{0,1,2,-1}) {
            for (int i=0; i<active.size() && keep.size()<4; i++) {
                PhotoSlides slide = active.get((first+i)%active.size());
                int pos = slide.index;
                if (slide.current != null && now >= slide.nextAt) pos++;
                keep.add(slide.photos[(pos+offset+slide.photos.length)%slide.photos.length]);
            }
        }
        ArrayList<String> missing = new ArrayList<>(keep);
        missing.removeAll(cache.keySet());
        return new JSONObject().put("keep",new JSONArray(keep)).put("missing",new JSONArray(missing))
            .put("prune",!keep.containsAll(cache.keySet())).toString();
    }

    public static synchronized void update(String selection, String encoded) throws JSONException {
        JSONArray keep = new JSONArray(selection);
        if (keep.length()>4) throw new IllegalArgumentException("Invalid slide window");
        LinkedHashSet<String> keys = new LinkedHashSet<>();
        for (int i=0;i<keep.length();i++) keys.add(keep.getString(i));
        cache.keySet().retainAll(keys);
        JSONObject data = new JSONObject(encoded);
        for (String key : keys) {
            if (data.has(key) && !cache.containsKey(key)) {
                String text = data.getString(key);
                if (text.length() <= 32768) cache.put(key, Base64.decode(text, Base64.DEFAULT));
            }
        }
    }

    void draw(View view, Canvas canvas, JSONObject settings, JSONObject sequence) {
        long interval = sequence == null ? LEGACY_INTERVAL :
            Math.min(3600000, Math.max(2000, sequence.optLong("intervalMs", LEGACY_INTERVAL)));
        String selection = settings == null ? "" : settings.optString("photos", "");
        long now = SystemClock.elapsedRealtime();
        synchronized (PhotoSlides.class) {
            if (!selection.equals(album)) {
                album = selection;
                photos = selection.isEmpty() ? new String[0] : selection.split(",");
                index = 0;
                transition.clear();
                current = null;
            }
            visible.put(this,now);
            if (photos.length > 0 && (current == null || (photos.length > 1 && now >= nextAt))) {
                int next = current == null ? index : (index+1)%photos.length;
                byte[] bytes = cache.get(photos[next]);
                if (bytes != null) {
                    Bitmap frame = BitmapFactory.decodeByteArray(bytes,0,bytes.length);
                    if (frame != null) {
                        transition.begin(current, sequence == null ? null : sequence.optJSONObject("effect"));
                        current = frame;
                        index = next;
                        nextAt = SystemClock.elapsedRealtime() + interval;
                        if (photos.length > 1 && view.isAttachedToWindow()) view.postInvalidateDelayed(interval);
                    }
                }
            }
        }
        canvas.drawColor(Color.BLACK);
        if (current != null && transition.draw(canvas, current, view.getWidth(), view.getHeight())) {
            view.postInvalidateOnAnimation();
        }
    }
}
