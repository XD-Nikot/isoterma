"""Fixed 5x5 July benchmark. Requires a local OSGeo4W QGIS LTR and Microsoft Excel."""
import json,os,sys,subprocess,time,csv,tempfile
from pathlib import Path
import win32com.client as win
import pypdfium2
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from climate import Store
from reports import pdf_report
from app import DEMO
OUT=ROOT/'evidence'
INPUT=(ROOT/'data/moscow-era5.grib').resolve()
CLOCK=time.perf_counter

def launch(g,temp):
    g=g.resolve()
    env=os.environ.copy()
    env.update(QT_QPA_PLATFORM='offscreen',QGIS_CUSTOM_CONFIG_PATH=str(temp/'qsettings'),
      PYTHONHOME=str(g/'apps/Python312'),PYTHONPATH=str(g/'apps/qgis-ltr/python'),
      QGIS_PREFIX_PATH=(g/'apps/qgis-ltr').as_posix(),PROJ_DATA=str(g/'share/proj'),GDAL_DATA=str(g/'apps/gdal/share/gdal'),
      GDAL_DRIVER_PATH=str(g/'apps/gdal/lib/gdalplugins'),PYTHONUTF8='1',GRIB_NORMALIZE_UNITS='NO',
      QT_PLUGIN_PATH=f'{g}/apps/qgis-ltr/qtplugins;{g}/apps/Qt5/plugins',
      PATH=f"{g}/apps/qgis-ltr/bin;{g}/apps/Qt5/bin;{g}/bin;"+env['PATH'])
    return subprocess.Popen([str(g/'bin/python.exe'),'-u',str(ROOT/'bench/qgis_worker.py')],env=env,
                        text=True,encoding='utf8',stdin=subprocess.PIPE,stdout=subprocess.PIPE)

def call(worker,op,**params):
    worker.stdin.write(json.dumps(dict(op=op,**params))+'\n');worker.stdin.flush()
    if op!='quit':return json.loads(worker.stdout.readline())

def excel_report(worker,excel,temp,i):
    img=temp/f'map{i}.png'
    dest=temp/f'excel{i}.pdf'
    t=CLOCK()
    fields=call(worker,'read',path=str(INPUT))
    read=CLOCK()
    book=excel.Workbooks.Add(-4167)
    try:
        sheet=book.Worksheets(1)
        sheet.Name="Data"
        sheet.Range("A2:D2").Value=(("Latitude","Longitude","Area km2","Normal"),)
        sheet.Range("E2:AL2").Value=(tuple(range(1991,2025)),)
        sheet.Range("A3:B27").Value=tuple((56-k//5/4,37+k%5/4) for k in range(25))
        sheet.Range("E3:AL27").Value=tuple(tuple(v) for v in fields)
        sheet.Range("C3:C27").FormulaR1C1='=6371^2*RADIANS(MIN(38,RC2+0.125)-MAX(37,RC2-0.125))*(SIN(RADIANS(MIN(56,RC1+0.125)))-SIN(RADIANS(MAX(55,RC1-0.125))))'
        sheet.Range("D3:D27").FormulaR1C1='=AVERAGE(RC5:RC34)'
        sheet.Range("AM3:AM27").FormulaR1C1='=RC38-RC4'
        sheet.Range("E29:AL29").FormulaR1C1='=SUMPRODUCT(R3C:R27C,R3C3:R27C3)/SUM(R3C3:R27C3)'
        sheet.Range("E30:AL30").FormulaR1C1='=R29C-SUMPRODUCT(R3C4:R27C4,R3C3:R27C3)/SUM(R3C3:R27C3)'
        sheet.Calculate()
        series=list(sheet.Range("E30:AL30").Value[0])
        delta=[u[0] for u in sheet.Range("AM3:AM27").Value]
        assert abs(series[-1]-2.1363919024)<1e-6
        calculated=CLOCK()
        call(worker,'render',path=str(img),values=delta)
        mapped=CLOCK()
        report=book.Sheets.Add()
        report.Name='Report'
        report.Range('A1').Value='Температура воздуха на высоте 2 м   /   Июль 2024 г.'
        report.Range('A1').Font.Size=16
        report.Range('A1').Font.Bold=True
        report.Range('A3').Value='ERA5 через Open-Meteo   •   База 1991–2020 гг.   •   55–56° с. ш. и 37–38° в. д.'
        report.Range('A5').Value='Аномалия по площади   '+format(series[-1],'+.2f').replace('.',',')+' °C     •     Учтено 25 из 25 ячеек'
        report.Range('A5').Font.Bold=True
        report.Shapes.AddPicture(str(img),False,True,116,81,258,258)
        report.Range('A25').Value='Карта отклонений. От светлого (+1,90 °C) к тёмному (+2,35 °C).'
        chart=report.ChartObjects().Add(2,398,495,234).Chart
        chart.ChartType=51
        s=chart.SeriesCollection().NewSeries()
        s.Values=sheet.Range('E30:AL30')
        s.XValues=sheet.Range('E2:AL2')
        chart.Axes(1).TickLabelPosition=-4134
        chart.HasLegend=False
        chart.HasTitle=True
        chart.ChartTitle.Text="Июльские аномалии по годам, °C"
        report.Range('A45').Value="Контрольная выгрузка QGIS и Excel. Исходные поля moscow-era5.grib."
        report.Range('A47').Value="ERA5 / Copernicus Climate Change Service и Open-Meteo. CC BY 4.0."
        report.Range('A48').Value="https://github.com/open-meteo/open-data  •  https://creativecommons.org/licenses/by/4.0/"
        report.Range('A47:A48').Font.Size=9
        report.PageSetup.PrintArea='$A$1:$K$49'
        report.PageSetup.Zoom=False
        report.PageSetup.FitToPagesWide=1
        report.PageSetup.FitToPagesTall=1
        report.ExportAsFixedFormat(0,str(dest))
        done=CLOCK()
        return series,dest,[read-t,calculated-read,mapped-calculated,done-mapped,done-t]
    finally:book.Close(False)

def local(temp,i):
    db=Store(temp/f'base{i}.db')
    dest=temp/f'local{i}.pdf'
    t=CLOCK()
    meta=db.load(INPUT.name,INPUT.read_bytes(),DEMO)
    read=CLOCK()
    r=db.run(meta['sha'],2024,7,meta['bounds'])
    calc=CLOCK()
    dest.write_bytes(pdf_report(r));done=CLOCK()
    return [v['value'] for v in r['series']],dest,[read-t,calc-read,0.,done-calc,done-t]

def main(g):
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        worker=launch(g,tmp)
        excel=win.DispatchEx("Excel.Application")
        excel.Visible=False
        excel.DisplayAlerts=False
        excel.ScreenUpdating=False
        try:
            versions=dict(qgis=json.loads(worker.stdout.readline()),excel=excel.Version,build=excel.Build)
            print(versions,flush=True)
            (OUT/'office.json').write_text(json.dumps(versions),encoding='utf8')
            with (OUT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
                out=csv.writer(f)
                out.writerow(['pair','method','read_s','calculate_s','map_separate_s','pdf_s','total_s','max_abs_error_34'])
                for i in range(8):
                    r={}
                    for mode in (['office','app'] if i%2==0 else ['app','office']):
                        r[mode]=excel_report(worker,excel,tmp,i) if mode=='office' else local(tmp,i)
                    gap=max(abs(a-b) for a,b in zip(r['app'][0],r['office'][0],strict=True))
                    assert gap<1e-6
                    for k,(v,p,ts) in r.items():
                        doc=pypdfium2.PdfDocument(p)
                        assert len(doc)==1 and '2,14' in doc[0].get_textpage().get_text_range()
                        doc.close()
                        if i==1:(OUT/(k+'-control.pdf')).write_bytes(p.read_bytes())
                        if i:out.writerow([i,k,*ts,gap])
                        print(i,k,ts[-1],gap,flush=True)
                    f.flush()
        finally:
            excel.Quit()
            if worker.poll() is None:call(worker,'quit');worker.wait(timeout=15)
if __name__=='__main__':main(Path(sys.argv[1]))

