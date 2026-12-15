package dk.ultrabarx.widgets;

import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.view.MotionEvent;
import android.view.View;
import org.json.JSONArray;
import org.json.JSONObject;

/** All geometry is in a normalized 240 by 180 card. */
final class HomeTile {
    private static JSONArray pending = new JSONArray();
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private JSONObject entity;
    private String widget;
    private long pulseStart;
    private JSONObject feedback;
    private int pulseMs = 260, holdMs = 2000, fadeMs = 240;

    private void bindFeedback(JSONObject spec) {
        feedback = spec.optJSONObject("_feedback");
        pulseMs = feedback == null ? 260 : feedback.optInt("pulseMs", 260);
        holdMs = feedback == null ? 2000 : feedback.optInt("holdMs", 2000);
        fadeMs = feedback == null ? 240 : feedback.optInt("fadeMs", 240);
    }

    private String caption(String key, String fallback) {
        return feedback == null ? fallback : feedback.optString(key, fallback);
    }
    private JSONArray pulseBox;
    private final Paint pulsePaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    void drawFeedback(View view, Canvas canvas){
        if(entity!=null && "cover".equals(entity.optString("domain"))){
            canvas.save();canvas.scale(view.getWidth()/240f,view.getHeight()/180f);
            blind(canvas,view,coverBackground,foreground,accent);canvas.restore();return;
        }
        if(entity!=null && "light".equals(entity.optString("domain"))){
            canvas.save();canvas.scale(view.getWidth()/240f,view.getHeight()/180f);
            drawCaption(canvas,view,tapCaption,foreground);canvas.restore();
        }
        if(pulseBox==null || packageFrame==null)return;
        float progress=(android.os.SystemClock.uptimeMillis()-pulseStart)/(float)pulseMs;
        if(progress>=1){pulseBox=null;return;}
        float sx=(float)view.getWidth()/packageFrame.optInt("width");
        float sy=(float)view.getHeight()/packageFrame.optInt("height");
        float cx=(pulseBox.optInt(0)+pulseBox.optInt(2)/2f)*sx;
        float cy=(pulseBox.optInt(1)+pulseBox.optInt(3)/2f)*sy;
        float radius=Math.min(pulseBox.optInt(2)*sx,pulseBox.optInt(3)*sy)*.5f;
        pulsePaint.setColor(Color.WHITE);
        pulsePaint.setAlpha(Math.round(96*(1-progress)));
        canvas.drawCircle(cx,cy,radius*(.48f+.50f*progress),pulsePaint);
        view.postInvalidateOnAnimation();
    }
    private float down, position;
    private boolean dragging, armed;
    private int accent, foreground,coverBackground;
    private static final int TRACK = 0xff344652;

    static synchronized String drain(){
        String result = pending.toString();
        pending = new JSONArray();
        return result;
    }
    private boolean has(String action){
        JSONArray list = entity == null ? null : entity.optJSONArray("actions");
        if(list != null) for(int i=0;i<list.length();i++) if(action.equals(list.optString(i))) return true;
        return false;
    }
    private JSONObject attributes(){
        JSONObject attrs=entity.optJSONObject("attributes");
        return attrs==null ? new JSONObject() : attrs;
    }
    private void label(Canvas c,String text,float x,float y,float size,int color){
        paint.setColor(color);paint.setTextSize(size);paint.setTypeface(Typeface.create("sans-serif-medium",0));
        int count=paint.breakText(text,true,226-x,null);
        c.drawText(text.substring(0,count),x,y,paint);
    }
    private void rect(Canvas c,float x,float y,float r,float b,int color){
        paint.setColor(color);c.drawRoundRect(x,y,r,b,4,4,paint);
    }
    private void circle(Canvas c,float x,float y,float radius,int color,int alpha){
        paint.setColor(color);paint.setAlpha(alpha);c.drawCircle(x,y,radius,paint);paint.setAlpha(255);
    }
    private void line(Canvas c,float x,float y,float endX,float endY,int color,float width){
        paint.setColor(color);paint.setStrokeWidth(width);paint.setStrokeCap(Paint.Cap.ROUND);
        c.drawLine(x,y,endX,endY,paint);
    }
    private void drawLamp(Canvas c,String state,boolean hideName,boolean small){
        boolean on="on".equals(state), known=on||"off".equals(state);
        boolean adjustable=has("set_color")||has("set_temperature")||has("set_brightness");
        int glow=on?0xffffd992:foreground;
        JSONArray rgb=entity==null?null:attributes().optJSONArray("rgb_color");
        if(on && rgb!=null && rgb.length()==3)glow=Color.rgb(rgb.optInt(0),rgb.optInt(1),rgb.optInt(2));
        c.save();c.translate(adjustable?29:120,adjustable?42:hideName?74:84);
        if(adjustable)c.scale(.44f,.44f);
        circle(c,0,0,45,glow,on?41:20);circle(c,0,0,34,glow,on?46:15);
        android.graphics.Path bulb=new android.graphics.Path();
        bulb.moveTo(-8,14);bulb.cubicTo(-8,5,-19,2,-19,-10);bulb.cubicTo(-19,-34,19,-34,19,-10);
        bulb.cubicTo(19,2,8,5,8,14);bulb.close();
        paint.setColor(glow);paint.setStrokeWidth(3.3f);paint.setStyle(on?Paint.Style.FILL_AND_STROKE:Paint.Style.STROKE);
        c.drawPath(bulb,paint);paint.setStyle(Paint.Style.FILL);
        line(c,-7,20,7,20,glow,3);line(c,-4,25,4,25,glow,3);
        if(on)for(int angle=-150;angle<=-30;angle+=30){
            float x=(float)Math.cos(Math.toRadians(angle)),y=(float)Math.sin(Math.toRadians(angle));
            line(c,27*x,-8+27*y,32*x,-8+32*y,glow,2);
        }
        c.restore();
        int baseline=adjustable?48:159;
        String caption=on?"On":known?"Off":"unknown".equals(state)?"Unknown":"Offline";
        if(!known)label(c,caption,adjustable?60:18,baseline,small?26:adjustable?19:23,foreground);
        if(known && has("toggle")){
            line(c,180,baseline-7,212,baseline-7,on?accent:0xff45555c,20);
            circle(c,on?212:180,baseline-7,7,on?0xff182730:0xffd3dadd,255);
        }
    }
    void draw(Canvas c,View view,String id,JSONObject spec,boolean fresh){
        bindFeedback(spec);
        JSONObject next=fresh?spec.optJSONObject("haState"):null;
        if(next==null || entity==null || !id.equals(widget) || !next.optString("entity_id").equals(entity.optString("entity_id"))) {
            dragging=false;armed=false;fadeStart=fadeOutAt=-1;
        }
        widget=id;entity=next;packageFrame=null;held=null;
        c.save();c.scale(view.getWidth()/240f,view.getHeight()/180f);
        c.drawColor(Color.parseColor(spec.optString("background","#192325")));
        foreground=Color.parseColor(spec.optString("textColor","#eef6f2"));accent=Color.parseColor(spec.optString("accent","#94d9bb"));
        boolean hideName=spec.optBoolean("hideDisplayName",false),small=view.getHeight()<160;
        String title=spec.optString("_cardTitle");
        boolean customTitle=spec.optBoolean("haCustomTitle",!title.isEmpty() && !"Home Assistant".equals(title) && !"Home Assistent Sync".equals(title));
        if(!customTitle)title=entity==null?spec.optString("haEntityName",spec.optString("entityId",title)):entity.optString("name",title);
        if(!hideName)DisplayName.draw(c,title,240,180,small,foreground);
        boolean lamp="light".equals(entity==null?spec.optString("haDomain"):entity.optString("domain"));
        if(lamp)drawLamp(c,entity==null?"unavailable":entity.optString("state"),hideName,small);
        if(entity==null){if(!lamp)label(c,spec.optString("entityId").isEmpty()?"Choose entity in Studio":"Offline",12,94,24,foreground);c.restore();return;}
        String state=entity.optString("state");
        if(!lamp && !"cover".equals(entity.optString("domain")))label(c,state+" "+(entity.isNull("unit_of_measurement")?"":entity.optString("unit_of_measurement")),12,54,24,accent);
        if("cover".equals(entity.optString("domain"))){
            blind(c,view,Color.parseColor(spec.optString("background","#192325")),foreground,accent);
        }else{
            if(!lamp && has("toggle"))label(c,"Tap to switch",120,52,14,foreground);
            else if(!lamp && (has("press")||has("turn_on")))label(c,has("press")?"Press":"Activate",130,52,17,foreground);
            if(has("set_brightness")){
                int percent=Math.round(attributes().optInt("brightness",0)*100/255f);
                label(c,"Brightness  "+percent+"%",12,77,13,foreground);
                rect(c,12,84,228,99,TRACK);rect(c,12,84,12+2.16f*percent,99,accent);
            }
            if(has("set_color")){
                label(c,"Colour",12,110,13,foreground);
                for(int x=12;x<228;x+=3)rect(c,x,113,x+3,126,Color.HSVToColor(new float[]{(x-12)*360/216f,1,1}));
                JSONArray rgb=attributes().optJSONArray("rgb_color");
                if(rgb!=null&&rgb.length()==3)rect(c,76,100,95,111,Color.rgb(rgb.optInt(0),rgb.optInt(1),rgb.optInt(2)));
            }
            if(has("set_temperature")){
                rect(c,12,130,228,152,TRACK);
                label(c,"Warm     "+attributes().optInt("color_temp_kelvin")+" K     Cool",18,146,13,foreground);
            }
        }
        if(lamp)drawCaption(c,view,tapCaption,foreground);
        c.restore();
    }
    private static synchronized void send(String widget,String entity,JSONObject command){
        try{
            if(pending.length()<16)pending.put(new JSONObject().put("widgetId",widget).put("entity",entity)
                    .put("createdAt",System.currentTimeMillis()).put("command",command));
        }catch(org.json.JSONException ignored){}
    }
    private JSONObject packageFrame, held;
    void bindFrame(String id, JSONObject spec, JSONObject frame, boolean fresh){
        bindFeedback(spec);
        JSONObject next=fresh?spec.optJSONObject("haState"):null;
        if(next==null || entity==null || !id.equals(widget) || !next.optString("entity_id").equals(entity.optString("entity_id"))){held=null;pulseBox=null;}
        if(next==null||!id.equals(widget)||entity==null||!next.optString("entity_id").equals(entity.optString("entity_id"))){armed=false;dragging=false;waitForReport=0;fadeStart=fadeOutAt=-1;}
        coverBackground=Color.parseColor(spec.optString("background","#192325"));
        foreground=Color.parseColor(spec.optString("textColor","#eef6f2"));accent=Color.parseColor(spec.optString("accent","#94d9bb"));
        entity=next;widget=id;packageFrame=frame;
    }
    private static float clamp(float value){return Math.max(0,Math.min(1,value));}
    private boolean packageTouch(View view,MotionEvent event){
        JSONArray regions=packageFrame.optJSONArray("controls");
        if(entity==null || regions==null){held=null;return false;}
        float x=event.getX()*packageFrame.optInt("width")/view.getWidth();
        float y=event.getY()*packageFrame.optInt("height")/view.getHeight();
        int type=event.getActionMasked();
        if(type==MotionEvent.ACTION_DOWN){
            held=null;
            for(int i=regions.length()-1;i>=0;i--){
                JSONObject region=regions.optJSONObject(i);JSONArray b=region.optJSONArray("box");
                if(x>=b.optInt(0)&&y>=b.optInt(1)&&x<b.optInt(0)+b.optInt(2)&&y<b.optInt(1)+b.optInt(3)){
                    held=region;down=y;
                    if("pulse".equals(region.optString("feedback"))){
                        pulseBox=b;pulseStart=android.os.SystemClock.uptimeMillis();
                        view.postInvalidateOnAnimation();
                    }
                    String a=region.optString("action");
                    if("cover".equals(a)||"brightness".equals(a)||"hue".equals(a)||"temperature".equals(a))
                        view.getParent().requestDisallowInterceptTouchEvent(true);
                    return true;
                }
            }
            return false;
        }
        if(held==null)return false;
        if(type==MotionEvent.ACTION_CANCEL){held=null;pulseBox=null;view.invalidate();return true;}
        if(type!=MotionEvent.ACTION_UP)return true;
        JSONObject region=held;held=null;
        JSONArray b=region.optJSONArray("box");
        float fx=clamp((x-b.optInt(0))/b.optInt(2)),fy=clamp((y-b.optInt(1))/b.optInt(3));
        JSONObject cmd=new JSONObject();String action;
        try{
            switch(region.optString("action")){
                case "power":action="toggle";break;
                case "activate":action="turn_on";break;
                case "press":action="press";break;
                case "stop":action="stop_cover";break;
                case "brightness":action="set_brightness";cmd.put("brightness_pct",Math.round(fx*100));break;
                case "temperature":
                    action="set_temperature";int min=attributes().optInt("min_color_temp_kelvin"),max=attributes().optInt("max_color_temp_kelvin");
                    cmd.put("color_temp_kelvin",min+Math.round(fx*(max-min)));break;
                case "hue":
                    action="set_color";int rgb=Color.HSVToColor(new float[]{fx*359,1,1});
                    cmd.put("rgb_color",new JSONArray().put(Color.red(rgb)).put(Color.green(rgb)).put(Color.blue(rgb)));break;
                default:return false;
            }
            sendAction(view,action,cmd);
        }catch(org.json.JSONException ignored){}
        return true;
    }
    private long waitForReport;
    private static final int FADE_IN_MS=150;
    private long fadeStart=-1, fadeOutAt=-1;
    private String tapCaption;
    private float readingOpacity(long now){
        if(fadeStart<0)return 0;
        float opacity=Math.min(1f,(now-fadeStart)/(float)FADE_IN_MS);
        return fadeOutAt<0?opacity:opacity*Math.max(0f,1f-Math.max(0L,now-fadeOutAt)/(float)fadeMs);
    }
    private int requestedPosition;
    private void blind(Canvas c,View view,int background,int fg,int tint){
        String state=entity.optString("state");
        int actual=attributes().optInt("current_position",-1);
        boolean valid=!"unavailable".equals(state)&&!"unknown".equals(state);
        if(actual==requestedPosition||!valid||!sameCover(gestureEntity,gestureWidget))waitForReport=0;
        boolean waiting=android.os.SystemClock.uptimeMillis()<waitForReport;
        int percent=dragging?Math.round(position):waiting?requestedPosition:valid?actual:-1;
        if(valid&&percent<0 && ("closed".equals(state)||"open".equals(state)))percent="open".equals(state)?100:0;
        rect(c,0,31,240,180,background);
        rect(c,16,33,224,140,TRACK);
        if(percent>=0){
            float end=36+(100-percent)*1.00f;
            rect(c,19,34,221,end+2,tint);
            for(float row=43;row<end-1;row+=9)line(c,20,row,220,row,TRACK,1);
            rect(c,16,end,224,end+3,fg);
        }
        if(valid)drawCaption(c,view,tapCaption!=null?tapCaption:percent>=0?percent+"%":null,fg);
        if(has("stop_cover"))label(c,"Stop",180,165,15,fg);
        if(waiting)view.postInvalidateDelayed(Math.max(1,waitForReport-android.os.SystemClock.uptimeMillis()));
    }
    private float startX,startY,startPosition;
    private String gestureEntity,gestureWidget;
    private long lastTap;
    private float tapX,tapY;
    private Runnable pendingTap;
    private boolean secondTap,stopPress;
    void resetGesture(View view){
        if(pendingTap!=null)view.removeCallbacks(pendingTap);
        pendingTap=null;armed=false;dragging=false;waitForReport=0;fadeStart=fadeOutAt=-1;
        gestureWidget=null;gestureEntity=null;
    }
    private boolean sameCover(String id,String card) {
        return id!=null && card!=null && entity!=null && "cover".equals(entity.optString("domain")) &&
            id.equals(entity.optString("entity_id")) && card.equals(widget);
    }
    private void coverCommand(String action,int percent) {
        if (!has(action)) return;
        try {
            JSONObject cmd=new JSONObject().put("action",action);
            if ("set_cover_position".equals(action)) cmd.put("position",percent);
            send(widget,entity.optString("entity_id"),cmd);
        } catch(org.json.JSONException ignored){}
    }
    private void coverEndpoint(boolean open) {
        String action=open?"open_cover":"close_cover";
        coverCommand(has(action)?action:"set_cover_position",open?100:0);
    }
    private void drawCaption(Canvas c,View view,String text,int color){
        if(text==null || fadeStart<0)return;
        long now=android.os.SystemClock.uptimeMillis();
        float opacity=readingOpacity(now);
        if(opacity>0){
            paint.setTextAlign(Paint.Align.CENTER);
            label(c,text,120,169,16,(color&0x00ffffff)|(Math.round(255*opacity)<<24));
            paint.setTextAlign(Paint.Align.LEFT);
        }
        if(now<fadeStart+FADE_IN_MS || fadeOutAt>=0 && now>=fadeOutAt && now<fadeOutAt+fadeMs)
            view.postInvalidateOnAnimation();
        else if(fadeOutAt>now)view.postInvalidateDelayed(fadeOutAt-now);
    }
    private void showTapCaption(View view,String caption){
        long now=android.os.SystemClock.uptimeMillis();
        fadeStart=now-Math.round(FADE_IN_MS*readingOpacity(now));
        fadeOutAt=now+holdMs;
        tapCaption=caption;
        view.invalidate();
    }
    private void sendAction(View view,String action,JSONObject cmd) throws org.json.JSONException{
        if(!has(action))return;
        send(widget,entity.optString("entity_id"),cmd.put("action",action));
        if("light".equals(entity.optString("domain")) && "toggle".equals(action)){
            String state=entity.optString("state");
            if("on".equals(state)||"off".equals(state))
                showTapCaption(view,"on".equals(state)?caption("off","Turning off"):caption("on","Turning on"));
        }
    }
    private void tapCover(View view,boolean open){
        if(!has(open?"open_cover":"close_cover") && !has("set_cover_position"))return;
        coverEndpoint(open);
        showTapCaption(view,open?caption("opening","Opening"):caption("closing","Closing"));
    }
    private boolean stopAt(View view,float x,float y) {
        if(!has("stop_cover"))return false;
        if(packageFrame==null)return x/view.getWidth()>.68f && y/view.getHeight()>.78f;
        JSONArray controls=packageFrame.optJSONArray("controls");
        for(int i=0;controls!=null&&i<controls.length();i++){
            JSONObject region=controls.optJSONObject(i);
            if(!"stop".equals(region.optString("action")))continue;
            JSONArray box=region.optJSONArray("box");
            float px=x*packageFrame.optInt("width")/view.getWidth(),py=y*packageFrame.optInt("height")/view.getHeight();
            return px>=box.optInt(0)&&px<box.optInt(0)+box.optInt(2)&&py>=box.optInt(1)&&py<box.optInt(1)+box.optInt(3);
        }
        return false;
    }
    private boolean coverTouch(View view,MotionEvent event){
        android.view.ViewConfiguration config=android.view.ViewConfiguration.get(view.getContext());
        int type=event.getActionMasked(),slop=config.getScaledTouchSlop();
        float x=event.getX(),y=event.getY();
        if(type==MotionEvent.ACTION_DOWN){
            String id=entity.optString("entity_id");
            secondTap=pendingTap!=null && id.equals(gestureEntity) && widget.equals(gestureWidget) &&
                event.getEventTime()-lastTap<=android.view.ViewConfiguration.getDoubleTapTimeout() &&
                Math.hypot(x-tapX,y-tapY)<=config.getScaledDoubleTapSlop();
            if(pendingTap!=null){
                view.removeCallbacks(pendingTap);
                if(!secondTap)pendingTap.run();
                pendingTap=null;
            }
            if(!has("set_cover_position")&&!has("open_cover")&&!has("close_cover")&&!has("stop_cover"))return false;
            gestureEntity=id;gestureWidget=widget;
            startX=x;startY=y;startPosition=android.os.SystemClock.uptimeMillis()<waitForReport?requestedPosition:attributes().optInt("current_position","closed".equals(entity.optString("state"))?0:100);
            stopPress=stopAt(view,x,y);armed=true;dragging=false;return true;
        }
        if(!armed || !sameCover(gestureEntity,gestureWidget))return false;
        float dx=x-startX,dy=y-startY;
        if(type==MotionEvent.ACTION_CANCEL||type==MotionEvent.ACTION_POINTER_DOWN||
                (!dragging && Math.abs(dx)>slop && Math.abs(dx)>Math.abs(dy))){
            armed=false;dragging=false;fadeStart=fadeOutAt=-1;view.invalidate();return true;
        }
        if(!dragging && Math.abs(dy)>slop){
            long now=android.os.SystemClock.uptimeMillis();
            tapCaption=null;
            fadeStart=now-Math.round(FADE_IN_MS*readingOpacity(now));fadeOutAt=-1;
            dragging=true;
        }
        if(dragging){
            view.getParent().requestDisallowInterceptTouchEvent(true);
            position=Math.max(0,Math.min(100,startPosition-dy*180f/view.getHeight()));view.invalidate();
        }
        if(type!=MotionEvent.ACTION_UP)return true;
        armed=false;
        if(dragging){
            fadeOutAt=android.os.SystemClock.uptimeMillis()+holdMs;
            dragging=false;
            if(has("set_cover_position")){
                requestedPosition=Math.round(position);
                waitForReport=android.os.SystemClock.uptimeMillis()+3000;
                coverCommand("set_cover_position",requestedPosition);
            }
            else coverEndpoint(dy<0);
        }else if(stopPress)coverCommand("stop_cover",0);
        else if(event.getEventTime()-event.getDownTime()<android.view.ViewConfiguration.getLongPressTimeout()){
            if(secondTap)tapCover(view,false);
            else {
                tapX=x;tapY=y;lastTap=event.getEventTime();
                String id=gestureEntity,card=gestureWidget;
                pendingTap=()->{pendingTap=null;if(view.isShown()&&sameCover(id,card))tapCover(view,true);};
                view.postDelayed(pendingTap,android.view.ViewConfiguration.getDoubleTapTimeout());
            }
        }
        view.invalidate();return true;
    }
    boolean touch(View view, MotionEvent event){
        if(entity!=null && "cover".equals(entity.optString("domain")))return coverTouch(view,event);
        if(packageFrame!=null)return packageTouch(view,event);
        if(entity==null)return false;
        float x=event.getX()*240/view.getWidth(),y=event.getY()*180/view.getHeight();
        int type=event.getActionMasked();
        if(type==MotionEvent.ACTION_DOWN){
            armed=true;down=y;dragging=false;
            if(y>=62)view.getParent().requestDisallowInterceptTouchEvent(true);
            return true;
        }
        if(!armed)return false;
        if(type==MotionEvent.ACTION_CANCEL){armed=false;dragging=false;view.invalidate();return true;}
        if(type!=MotionEvent.ACTION_UP)return true;
        armed=false;dragging=false;view.invalidate();
        float fraction=Math.max(0,Math.min(1,(x-12)/216f));
        JSONObject cmd=new JSONObject();String action="";
        try{
            if(y>=62&&y<=102&&has("set_brightness")){
                action="set_brightness";cmd.put("brightness_pct",Math.round(fraction*100));
            }else if(y>102&&y<=128&&has("set_color")){
                action="set_color";int rgb=Color.HSVToColor(new float[]{fraction*359,1,1});
                cmd.put("rgb_color",new JSONArray().put(Color.red(rgb)).put(Color.green(rgb)).put(Color.blue(rgb)));
            }else if(y>128&&y<=154&&has("set_temperature")){
                int min=attributes().optInt("min_color_temp_kelvin"),max=attributes().optInt("max_color_temp_kelvin");
                action="set_temperature";cmd.put("color_temp_kelvin",min+Math.round(fraction*(max-min)));
            }else if(y<62||!(has("set_color")||has("set_temperature")||has("set_brightness"))){
                action=has("toggle")?"toggle":has("press")?"press":"turn_on";
            }
            sendAction(view,action,cmd);
        }catch(org.json.JSONException ignored){}
        return true;
    }
}
