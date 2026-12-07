package dk.ultrabarx.widgets;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.widget.*;
import org.json.*;
import java.util.ArrayDeque;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;

/** Signed companion APKs can supply read-only guide pages rendered inside a liquid panel. */
final class GuidePanel {
    private static final Map<String, GuidePanel> cache = new ConcurrentHashMap<>();
    private final JSONObject pages;
    private final Drawable artwork;
    private Drawable activeArtwork;
    private Drawable atlas;
    private final Context host;
    private final String pkg;
    private volatile long activeUntil;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private GuidePanel(Context host, String pkg, JSONObject pages, Drawable artwork) {
        this.host = host; this.pkg = pkg; this.pages = pages; this.artwork = artwork;
    }
    static GuidePanel find(Context context, JSONObject spec) {
        if (spec == null || !"scene".equals(spec.optString("kind"))) return null;
        String pkg = spec.optString("companionApp");
        if (pkg.isEmpty()) return null;
        GuidePanel result = cache.get(pkg);
        if (result == null) {
            JSONObject pages = null; Drawable art = null, active = null, map = null;
            try {
                PackageManager pm = context.getPackageManager();
                ApplicationInfo info = pm.getApplicationInfo(pkg, PackageManager.GET_META_DATA);
                if (info.metaData != null && info.metaData.getInt("ultrabar.guidePanel") == 1) {
                    Context app = context.createPackageContext(pkg, 0);
                    try (InputStream input = app.getAssets().open("ultrabar-panel.json")) {
                        ByteArrayOutputStream out = new ByteArrayOutputStream();
                        byte[] bytes = new byte[4096]; int count;
                        while ((count = input.read(bytes)) != -1) {
                            if (out.size()+count > 131072) throw new java.io.IOException("Panel too large");
                            out.write(bytes,0,count);
                        }
                        JSONObject data = new JSONObject(out.toString("UTF-8"));
                        if (data.getInt("api")==1 && data.getJSONObject("pages").has("home")) {
                            art = pm.getApplicationIcon(info);
                            active = resource(app,data.optString("activeArtwork"));
                            map = resource(app,data.optString("mapArtwork"));
                            pages = data.getJSONObject("pages");
                        }
                    }
                }
            } catch (Exception e) { android.util.Log.w("StudioGuide","Unavailable panel: "+pkg,e); }
            result = new GuidePanel(context.getApplicationContext(),pkg,pages,art);
            result.activeArtwork = active;
            result.atlas = map;
            cache.put(pkg,result);
        }
        return result.pages == null ? null : result;
    }
    private static Drawable resource(Context app, String name) {
        if (!name.matches("[a-z][a-z0-9_]{0,63}")) return null;
        int id = app.getResources().getIdentifier(name, "drawable", app.getPackageName());
        return id == 0 ? null : app.getDrawable(id);
    }
    static void poll() {
        for (GuidePanel item : cache.values()) {
            if (item.pages == null) continue;
            try {
                Uri uri=Uri.parse("content://"+item.pkg+".widgetstatus");
                Bundle state=item.host.getContentResolver().call(uri,"status",null,null);
                item.activeUntil=state == null ? 0 : Math.min(state.getLong("activeUntil"),SystemClock.elapsedRealtime()+30000);
            } catch (RuntimeException e) { item.activeUntil=0; }
        }
    }
    void draw(Canvas c,int w,int h) {
        Drawable tile = SystemClock.elapsedRealtime() < activeUntil && activeArtwork != null ? activeArtwork : artwork;
        tile.setBounds(0,0,w,h); tile.draw(c);
        if (SystemClock.elapsedRealtime() >= activeUntil) return;
        paint.setColor(0xe6172823); c.drawRoundRect(w*.20f, h*.08f,w*.80f,h*.23f,15,15,paint);
        paint.setColor(0xffc2ffdb);paint.setTextSize(h*.065f);
        paint.setTypeface(Typeface.DEFAULT_BOLD);paint.setTextAlign(Paint.Align.CENTER);
        c.drawText("Game running",w*.5f,h*.18f,paint);
    }
    static final class Pages extends LinearLayout {
        final GuidePanel guide;
        final Runnable close;
        final ArrayDeque<String> stack = new ArrayDeque<>();
        Pages(Context c,GuidePanel guide,Runnable close) {
            super(c);this.guide=guide;this.close=close;
            setOrientation(HORIZONTAL);show("home");
        }
        void back() { if (stack.size()<=1) close.run(); else {stack.pop();render();} }
        private void show(String id) { if (stack.size()<12 && guide.pages.optJSONObject(id)!=null) {stack.push(id);render();} }
        private TextView label(String s,int size,int color,boolean bold) {
            TextView t=new TextView(getContext());t.setText(s);t.setTextColor(color);t.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX,size);
            if(bold)t.setTypeface(Typeface.DEFAULT_BOLD);return t;
        }
        private void render() {
            removeAllViews();
            JSONObject page=guide.pages.optJSONObject(stack.peek());
            LinearLayout content=new LinearLayout(getContext());
            content.setOrientation(VERTICAL);content.setPadding(24,12,24,12);
            addView(content,new LayoutParams(0,-1,1));
            LinearLayout header=new LinearLayout(getContext());header.setGravity(Gravity.CENTER_VERTICAL);
            if(stack.size()>1) {
                TextView back=label("‹  Back",18,0xffb5f2d5,true);back.setGravity(Gravity.CENTER);
                back.setOnClickListener(v->back());header.addView(back,92,42);
            }
            header.addView(label(page.optString("title"),27,Color.WHITE,true),new LayoutParams(0,-2,1));
            TextView fold=label("Fold ▾",18,0xffb5f2d5,true);fold.setGravity(Gravity.CENTER);
            fold.setOnClickListener(v->close.run());header.addView(fold,92,42);content.addView(header);
            HorizontalScrollView scroll=new HorizontalScrollView(getContext());scroll.setFillViewport(true);
            LinearLayout row=new LinearLayout(getContext());row.setGravity(Gravity.CENTER_VERTICAL);scroll.addView(row);
            JSONArray cards=page.optJSONArray("cards");
            for(int i=0;cards!=null && i<Math.min(32,cards.length());i++) {
                JSONObject item=cards.optJSONObject(i);if(item==null) continue;
                LinearLayout card=new LinearLayout(getContext());card.setGravity(Gravity.CENTER_VERTICAL);card.setOrientation(VERTICAL);card.setPadding(20,8,20,8);
                GradientDrawable bg=new GradientDrawable();bg.setColor(0xff243331);bg.setCornerRadius(15);card.setBackground(bg);
                card.addView(label(item.optString("label"),24,0xfff1f8f6,true));
                card.addView(label(item.optString("detail"),17,0xffc5d6cd,false));
                String next=item.optString("next");
                if(guide.pages.has(next)) {card.setFocusable(true);card.setOnClickListener(v->show(next));}
                LayoutParams lp=new LayoutParams(-2,-1);lp.setMargins(0,6,12,6);card.setMinimumWidth(180);row.addView(card,lp);
            }
            content.addView(scroll,new LayoutParams(-1,0,1));
            JSONArray pin = page.optJSONArray("pin");
            if (guide.atlas != null && pin != null && pin.length()==2) {
                double x=pin.optDouble(0), y=pin.optDouble(1);
                if (x>=0 && x<=1 && y>=0 && y<=1) {
                    GuideMap map=new GuideMap(getContext(),guide.atlas,(float)x,(float)y);
                    map.setContentDescription("Zoom map: "+page.optString("title"));
                    addView(map,new LayoutParams(-2,-1));
                }
            }
            if(page.has("note")) content.addView(label(page.optString("note"),16,0xffc5d6cd,false));
        }
    }
}
