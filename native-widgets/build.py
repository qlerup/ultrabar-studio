from pathlib import Path
import subprocess,os
ROOT=Path(__file__).resolve().parent
SDK=Path(os.environ.get('ULTRABAR_ANDROID_SDK',ROOT.parent/'tools/android-sdk'))
BUILD=ROOT/'build'
CLASSES=BUILD/'classes'
STUBS=BUILD/'compile-stubs'
CLASSES.mkdir(parents=True,exist_ok=True)
for p in CLASSES.rglob('*.class'):p.unlink()
def run(*args):subprocess.run([str(a) for a in args],check=True,cwd=ROOT)
TESTS=BUILD/'tests'
TESTS.mkdir(parents=True,exist_ok=True)
run('javac','-d',TESTS,ROOT/'src/dk/ultrabarx/widgets/DrivePage.java',ROOT/'tests/DrivePageTest.java')
run('java','-cp',TESTS,'DrivePageTest')
run('javac','-encoding','UTF-8','-d',TESTS,ROOT/'src/dk/ultrabarx/widgets/LiquidGeometry.java',ROOT/'tests/LiquidGeometryTest.java')
run('java','-cp',TESTS,'LiquidGeometryTest')
run('javac','-encoding','UTF-8','-d',TESTS,ROOT/'src/dk/ultrabarx/widgets/BambuPresentation.java',ROOT/'tests/BambuPresentationTest.java')
run('java','-cp',TESTS,'dk.ultrabarx.widgets.BambuPresentationTest')
run('javac','-encoding','UTF-8','-d',TESTS,ROOT/'src/dk/ultrabarx/widgets/MotionTrack.java',ROOT/'tests/MotionTrackTest.java')
run('java','-cp',TESTS,'dk.ultrabarx.widgets.MotionTrackTest')
android=SDK/'android-35/android.jar'
run('javac','-encoding','UTF-8','-source','8','-target','8','-classpath',android,'-d',STUBS,*ROOT.glob('compile-stubs/**/*.java'))
run('javac','-encoding','UTF-8','-source','8','-target','8','-classpath',os.pathsep.join(map(str,(android,STUBS))),'-d',CLASSES,*ROOT.glob('src/**/*.java'))
run('java','-cp',SDK/'android-15/lib/d8.jar','com.android.tools.r8.D8','--lib',SDK/'android-35/android.jar','--min-api','26','--output',BUILD,*CLASSES.rglob('*.class'))
(ROOT.parent/'workspace/assets/native/studio-widgets.dex').write_bytes((BUILD/'classes.dex').read_bytes())
