"""Standalone PyQGIS worker for the fixed July benchmark, driven via stdin/stdout."""
import json,os,sys
from qgis.core import (QgsApplication,Qgis,QgsRasterLayer,QgsVectorLayer,QgsGeometry,QgsRectangle,
                       QgsFeature,QgsFillSymbol,QgsMapSettings,QgsMapRendererParallelJob)
from qgis.PyQt.QtCore import QSize

def read_file(path):
    layer=QgsRasterLayer(path,'ERA5','gdal')
    if not layer.isValid() or layer.bandCount()!=408:raise RuntimeError("Expected 408 monthly fields")
    p=layer.dataProvider()
    fields=[]
    for band in range(7,409,12):
        block=p.block(band,layer.extent(),5,5)
        field=[block.value(i,j) for i in range(5) for j in range(5)]
        if min(field)<200 or max(field)>350:raise ValueError("Expected Kelvin. Check GRIB_NORMALIZE_UNITS")
        fields.append([v-273.15 for v in field])
    return list(map(list,zip(*fields)))


def draw(values,path):
    layers=[]
    for k,v in enumerate(values):
        i,j=divmod(k,5)
        lat=56-i/4;lon=37+j/4
        lyr=QgsVectorLayer("Polygon?crs=EPSG:4326",str(k),"memory")
        f=QgsFeature()
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(max(37,lon-.125),max(55,lat-.125),
                                                          min(38,lon+.125),min(56,lat+.125))))
        lyr.dataProvider().addFeatures([f]);lyr.updateExtents()
        # Magnify within-map contrast for this particular July field.
        z=max(0.,min(1.,(v-1.9)/.45))
        color=f"240,{round(214-135*z)},{round(166-105*z)}"
        lyr.renderer().setSymbol(QgsFillSymbol.createSimple({'color':color,'outline_color':'white','outline_width':'0.35'}))
        layers.append(lyr)
    options=QgsMapSettings()
    options.setDestinationCrs(layers[0].crs())
    options.setExtent(QgsRectangle(37,55,38,56))
    options.setOutputSize(QSize(650,650))
    options.setLayers(layers)
    job=QgsMapRendererParallelJob(options)
    job.start();job.waitForFinished()
    im=job.renderedImage()
    if im.isNull() or im.pixelColor(60,60).name()=='#ffffff':raise RuntimeError("Empty map")
    if not im.save(path,'PNG'):raise RuntimeError("Map save failed")
    return True

app=QgsApplication([],False);app.initQgis()
print(json.dumps(Qgis.QGIS_VERSION),flush=True)
for line in sys.stdin:
    q=json.loads(line)
    if q['op']=='quit':break
    result=read_file(q['path']) if q['op']=='read' else draw(q['values'],q['path'])
    print(json.dumps(result),flush=True)
app.exitQgis()
