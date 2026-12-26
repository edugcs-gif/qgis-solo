"""Teste do Comprimento e Área: opção "Área na parte visível do polígono".

Rodar na raiz do repositório (fica fora do zip do complemento):
    "C:\\Program Files\\QGIS 3.44.12\\bin\\python-qgis-ltr.bat" testes\\teste_area_parte_visivel.py
"""
import os, sys
from unittest import mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QColor, QImage, QPainter
from qgis.PyQt.QtWidgets import QMainWindow
from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsPointXY,
                       QgsProject, QgsRectangle, QgsSettings, QgsVectorLayer)
from qgis.gui import QgsMapCanvas

QCoreApplication.setOrganizationName('teste_ferramentas_solo')
QCoreApplication.setApplicationName('teste_area_visivel')
app = QgsApplication([], True)
app.initQgis()
QgsSettings().clear()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'codigo'))
from ferramentas_solo.medidas.comprimento import ComprimentoSegmentos, ancora_area

G = QgsGeometry.fromWkt
tela = QgsRectangle(80, -20, 200, 30)

# 1) lote comprido que sai da tela: o centroide (50, 5) fica fora; a parte visível é de x=80 a 100
lote = G('POLYGON((0 0, 100 0, 100 10, 0 10, 0 0))')
p = ancora_area(lote, tela, False, 0.1)
assert (p.x(), p.y()) == (50, 5)
p = ancora_area(lote, tela, True, 0.1)
print('1) parte visível: %.2f, %.2f' % (p.x(), p.y()))
assert 80 < p.x() < 100 and lote.contains(QgsGeometry.fromPointXY(p))

# 2) lote em U todo na tela: o centroide cai no vão, fora do lote; a âncora visível cai dentro
em_l = G('POLYGON((100 0, 160 0, 160 25, 150 25, 150 5, 110 5, 110 25, 100 25, 100 0))')
c = ancora_area(em_l, tela, False, 0.1)
v = ancora_area(em_l, tela, True, 0.1)
print('2) lote em U: centroide dentro=%s, visível dentro=%s'
      % (em_l.contains(QgsGeometry.fromPointXY(c)), em_l.contains(QgsGeometry.fromPointXY(v))))
assert not em_l.contains(QgsGeometry.fromPointXY(c)) and em_l.contains(QgsGeometry.fromPointXY(v))

# 3) fora da tela: sem rótulo; inválido (gravata) que entra na tela: ainda acha um ponto
assert ancora_area(G('POLYGON((300 0, 310 0, 310 10, 300 10, 300 0))'), tela, True, 0.1) is None
assert ancora_area(G('POLYGON((60 0, 120 10, 120 0, 60 10, 60 0))'), tela, True, 0.1) is not None

# 4) desenhando de verdade: com a opção, o rótulo azul da área aparece; sem ela, não
camada = QgsVectorLayer('Polygon?crs=EPSG:31982', 'Lotes', 'memory')
f = QgsFeature(); f.setGeometry(lote); camada.dataProvider().addFeature(f)
QgsProject.instance().addMapLayer(camada)
camada.startEditing()
janela = QMainWindow(); canvas = QgsMapCanvas(janela); janela.setCentralWidget(canvas); janela.resize(600, 300)
janela.show()
canvas.setDestinationCrs(QgsCoordinateReferenceSystem('EPSG:31982'))
canvas.setLayers([camada]); canvas.setExtent(tela); app.processEvents()
iface = mock.MagicMock(); iface.mapCanvas.return_value = canvas; iface.mainWindow.return_value = janela
comp = ComprimentoSegmentos(iface)
comp.mode = 'area'


def azuis():
    img = QImage(canvas.width(), canvas.height(), QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255))
    pintor = QPainter(img)
    comp._draw(pintor)
    pintor.end()
    return sum(1 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
               if QColor(img.pixel(x, y)).blue() > 150 and QColor(img.pixel(x, y)).red() < 60)


sem, com = azuis(), None
comp.area_visivel = True
com = azuis()
print('4) pixels do rótulo: sem a opção %d, com a opção %d' % (sem, com))
assert sem == 0 and com > 20

# 5) a opção no menu da seta do botão, salva nas configurações
from qgis.PyQt.QtWidgets import QToolBar
comp2 = ComprimentoSegmentos(iface, toolbar=QToolBar())
comp2.initGui()
acao = [a for a in comp2.actions if a.text() == 'Área na parte visível do polígono'][0]
assert acao.isCheckable() and not acao.isChecked()
acao.setChecked(True)
assert comp2.area_visivel and QgsSettings().value('ComprimentoSegmentos/area_visivel', type=bool)
assert ComprimentoSegmentos(iface).area_visivel, 'a opção fica salva'
comp2.unload()
print('OK - área na parte visível do polígono')
