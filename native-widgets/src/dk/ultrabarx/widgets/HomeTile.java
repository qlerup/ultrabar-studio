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
    private float down, position;
    private boolean dragging, armed;
    private int accent, foreground;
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
    void draw(Canvas c,View view,String id,JSONObject spec,boolean fresh){
        JSONObject next=fresh?spec.optJSONObject("haState"):null;
        if(next==null || entity==null || !id.equals(widget) || !next.optString("entity_id").equals(entity.optString("entity_id"))) {
            dragging=false;armed=false;
        }
        widget=id;entity=next;
        c.save();c.scale(view.getWidth()/240f,view.getHeight()/180f);
        c.drawColor(Color.parseColor(spec.optString("background","#192325")));
        foreground=Color.parseColor(spec.optString("textColor","#eef6f2"));accent=Color.parseColor(spec.optString("accent","#94d9bb"));
        label(c,entity==null?"Home Assistant":entity.optString("name"),12,24,17,foreground);
        if(entity==null){label(c,spec.optString("entityId").isEmpty()?"Choose entity in Studio":"Offline",12,94,24,foreground);c.restore();return;}
        String state=entity.optString("state");
        label(c,state+" "+(entity.isNull("unit_of_measurement")?"":entity.optString("unit_of_measurement")),12,54,24,accent);
        if("cover".equals(entity.optString("domain"))){
            float value=dragging?position:attributes().optInt("current_position","closed".equals(state)?0:100);
            rect(c,12,68,228,172,TRACK);
            float bottom=72+(100-value)*.93f;
            rect(c,17,71,223,bottom+4,accent);
            for(int y=79;y<bottom;y+=9)rect(c,18,y,222,y+1,TRACK);
            if(has("open_cover")||has("close_cover")||has("set_cover_position")) label(c,"Swipe up / down",20,163,14,foreground);
            if(has("stop_cover"))label(c,"Stop",177,52,16,foreground);
        }else{
            if(has("toggle"))label(c,"Tap to switch",120,52,14,foreground);
            else if(has("press")||has("turn_on"))label(c,has("press")?"Press":"Activate",130,52,17,foreground);
            if(has("set_brightness")){
                int percent=Math.round(attributes().optInt("brightness",0)*100/255f);
                label(c,"Brightness  "+percent+"%",12,77,13,foreground);
                rect(c,12,84,228,99,TRACK);rect(c,12,84,12+2.16f*percent,99,accent);
            }
            if(has("set_color")){
                label(c,"Colour",12,118,13,foreground);
                for(int x=12;x<228;x+=3)rect(c,x,124,x+3,143,Color.HSVToColor(new float[]{(x-12)*360/216f,1,1}));
                JSONArray rgb=attributes().optJSONArray("rgb_color");
                if(rgb!=null&&rgb.length()==3)rect(c,76,107,95,119,Color.rgb(rgb.optInt(0),rgb.optInt(1),rgb.optInt(2)));
            }
            if(has("set_temperature")){
                rect(c,12,151,228,175,TRACK);
                label(c,"Warm     "+attributes().optInt("color_temp_kelvin")+" K     Cool",18,168,13,foreground);
            }
        }
        c.restore();
    }
    private static synchronized void send(String widget,String entity,JSONObject command){
        try{
            if(pending.length()<16)pending.put(new JSONObject().put("widgetId",widget).put("entity",entity)
                    .put("createdAt",System.currentTimeMillis()).put("command",command));
        }catch(org.json.JSONException ignored){}
    }
    boolean touch(View view, MotionEvent event){
        if(entity==null)return false;
        float x=event.getX()*240/view.getWidth(),y=event.getY()*180/view.getHeight();
        boolean cover="cover".equals(entity.optString("domain"));
        int type=event.getActionMasked();
        if(type==MotionEvent.ACTION_DOWN){
            armed=true;down=y;dragging=false;
            if(cover || y>=62)view.getParent().requestDisallowInterceptTouchEvent(true);
            return true;
        }
        if(!armed)return false;
        if(type==MotionEvent.ACTION_MOVE && cover && Math.abs(y-down)>5){
            dragging=true;position=Math.max(0,Math.min(100,(172-y)*100/104));view.invalidate();
        }
        if(type==MotionEvent.ACTION_CANCEL){armed=false;dragging=false;view.invalidate();return true;}
        if(type!=MotionEvent.ACTION_UP)return true;
        armed=false;dragging=false;view.invalidate();
        float fraction=Math.max(0,Math.min(1,(x-12)/216f));
        JSONObject cmd=new JSONObject();String action="";
        try{
            if(cover){
                if(Math.abs(y-down)>6){
                    if(has("set_cover_position")){
                        action="set_cover_position";cmd.put("position",Math.round(Math.max(0,Math.min(100,(172-y)*100/104))));
                    }else action=y<down?"open_cover":"close_cover";
                }else if(x>160&&y<62)action="stop_cover";
            }else if(y>=62&&y<=102&&has("set_brightness")){
                action="set_brightness";cmd.put("brightness_pct",Math.round(fraction*100));
            }else if(y>102&&y<=147&&has("set_color")){
                action="set_color";int rgb=Color.HSVToColor(new float[]{fraction*359,1,1});
                cmd.put("rgb_color",new JSONArray().put(Color.red(rgb)).put(Color.green(rgb)).put(Color.blue(rgb)));
            }else if(y>147&&has("set_temperature")){
                int min=attributes().optInt("min_color_temp_kelvin"),max=attributes().optInt("max_color_temp_kelvin");
                action="set_temperature";cmd.put("color_temp_kelvin",min+Math.round(fraction*(max-min)));
            }else if(y<62||!(has("set_color")||has("set_temperature")||has("set_brightness"))){
                action=has("toggle")?"toggle":has("press")?"press":"turn_on";
            }
            if(has(action))send(widget,entity.optString("entity_id"),cmd.put("action",action));
        }catch(org.json.JSONException ignored){}
        return true;
    }
}
