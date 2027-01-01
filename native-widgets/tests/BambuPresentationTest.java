package dk.ultrabarx.widgets;

public class BambuPresentationTest {
    private static void check(boolean value) { if (!value) throw new AssertionError(); }
    public static void main(String[] args) {
        check(BambuPresentation.pageStep(-90,12,8)==1);
        check(BambuPresentation.pageStep(110,-10,8)==-1);
        check(BambuPresentation.pageStep(15,1,8)==0);
        check(BambuPresentation.pageStep(60,70,8)==0);
        check(BambuPresentation.pageStep(0,90,8)==0);
        check(BambuPresentation.audioAction(-120,10,8,true,9,10)==10);
        check(BambuPresentation.audioAction(120,10,8,true,9,10)==9);
        check(BambuPresentation.audioAction(-120,10,8,true,-1,-1)==-1);
        check(BambuPresentation.audioAction(2,1,8,false,9,10)==0);
        check(BambuPresentation.audioAction(2,1,8,true,9,10)==-1);
        check(BambuPresentation.audioAction(8,90,8,true,9,10)==-1);
        check(BambuPresentation.audioAction(60,70,8,true,9,10)==-1);
        check(BambuPresentation.audioFraction(0,48000,250)==.25f);
        check(BambuPresentation.audioFraction(12000,48000,250)==.5f);
        check(BambuPresentation.audioFraction(12000,48000,900)==1f);
        check(BambuPresentation.audioFraction(0,0,500)==0f);
        check(!BambuPresentation.downward(0,5,8));
        check(!BambuPresentation.downward(60,20,8));
        check(!BambuPresentation.downward(0,-80,8));
        check(BambuPresentation.downward(5,50,8));
        check(!BambuPresentation.dismiss(10,240,8));
        check(BambuPresentation.dismiss(50,240,8));
        check(BambuPresentation.fittedTextSize(52, 86, 110) == 52);
        check(BambuPresentation.fittedTextSize(52, 120, 110) < 52);
        check(Math.abs(BambuPresentation.fittedTextSize(52, 120, 110) * 120 / 52 - 110) < .01f);
        System.out.println("Bambu presentation checks passed");
    }
}
