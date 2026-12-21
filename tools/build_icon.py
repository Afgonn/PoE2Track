"""Compile the native application icon from its vector paths, including small Windows sizes."""
import struct
from pathlib import Path
from PySide6.QtCore import QBuffer,QIODevice
from PySide6.QtGui import QGuiApplication,QIcon

def compile_icon():
    app=QGuiApplication.instance() or QGuiApplication([])
    folder=Path(__file__).resolve().parents[1]/"data"
    icon=QIcon(str(folder/"crest.svg"))
    images=[]
    sizes=(16,20,24,32,40,48,64,96,128,256)
    for size in sizes:
        bitmap=icon.pixmap(size,size)
        assert not bitmap.isNull() and bitmap.width()==size
        buffer=QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        assert bitmap.save(buffer,"PNG")
        images.append(bytes(buffer.data()))
    offset=6+16*len(sizes)
    index=struct.pack("<HHH",0,1,len(sizes))
    for size,image in zip(sizes,images):
        index+=struct.pack("<BBBBHHII",size%256,size%256,0,0,1,32,len(image),offset)
        offset+=len(image)
    (folder/"crest.ico").write_bytes(index+b"".join(images))

if __name__=="__main__":
    compile_icon()
