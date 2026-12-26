"""Teste das aderências estilo AutoCAD (Perpendicular, Paralelo, Extensão, interseção aparente,
Tab, F3 e a janela) nas ferramentas Desenhar e Mover vértice.

Rodar na raiz do repositório (fica fora do zip do complemento):
    "C:\\Program Files\\QGIS 3.44.12\\bin\\python-qgis-ltr.bat" testes\\teste_aderencias_autocad.py
"""
import math, os, sys, time
from unittest import mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QPoint, Qt
from qgis.PyQt.QtGui import QKeyEvent
from qgis.PyQt.QtWidgets import QAction, QApplication, QMainWindow
from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsPointXY,
                       QgsProject, QgsRectangle, QgsSettings, QgsVectorLayer)
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent

QCoreApplication.setOrganizationName('teste_ferramentas_solo')
QCoreApplication.setApplicationName('teste_aderencias')
app = QgsApplication([], True)
app.initQgis()
QgsSettings().clear()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'codigo'))
from ferramentas_solo.guias.aderencias import Aderencias
from ferramentas_solo.guias.ferramentas import FerramentaDesenhar, FerramentaMoverVertice
from ferramentas_solo.guias.meio import AderenciaMeio
from ferramentas_solo.guias.compat import POLIGONO

P = QgsPointXY
crs = QgsCoordinateReferenceSystem('EPSG:31982')


def camada(nome, wkts):
    lyr = QgsVectorLayer('Polygon?crs=EPSG:31982', nome, 'memory')
    for w in wkts:
        f = QgsFeature(); f.setGeometry(QgsGeometry.fromWkt(w)); lyr.dataProvider().addFeature(f)
    QgsProject.instance().addMapLayer(lyr)
    return lyr


# lote oblíquo (lados A: (0,0)-(20,10) e B: (20,10)-(15,25)) e um lote quadrado à direita
lotes = camada('Lotes', ['POLYGON((0 0, 20 10, 15 25, -5 15, 0 0))', 'POLYGON((40 0, 50 0, 50 10, 40 10, 40 0))'])
edif = camada('Edif', ['POLYGON((25 14, 31 14, 31 20, 25 20, 25 14))'])
edif.startEditing()

janela = QMainWindow()
canvas = QgsMapCanvas(janela)
janela.setCentralWidget(canvas)
janela.resize(800, 600)
janela.show()
canvas.setDestinationCrs(crs)
canvas.setLayers([edif, lotes])
canvas.setExtent(QgsRectangle(-20, -20, 80, 40))
canvas.refresh()
app.processEvents()

iface = mock.MagicMock()
iface.mapCanvas.return_value = canvas
iface.mainWindow.return_value = janela
iface.activeLayer.return_value = edif
meio = AderenciaMeio(iface)
meio.criar_acao(janela)
ader = Aderencias(iface, meio)
ader.criar_acao(janela)
desenhar = FerramentaDesenhar(iface, QAction(janela), meio=meio, aderencias=ader)
mover = FerramentaMoverVertice(iface, QAction(janela), meio=meio, aderencias=ader)
TOL = desenhar._tol()
print('tolerância: %.2f m' % TOL)


def esperar(ms):
    fim = time.time() + ms / 1000.0
    while time.time() < fim:
        app.processEvents()
        time.sleep(0.01)


def evento(pt):
    px = canvas.getCoordinateTransform().transform(pt)
    return QgsMapMouseEvent(canvas, QEvent.Type.MouseMove, QPoint(int(round(px.x())), int(round(px.y()))),
                            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)


def resolver_desenho(pt):
    """Move o mouse até pt e devolve o ponto e o rótulo que a ferramenta mostra."""
    desenhar.canvasMoveEvent(evento(pt))
    p = desenhar.toMapCoordinates(desenhar._ult_pos)
    q, rot, _ = desenhar._resolver_desenho(p, desenhar._guias_todas())
    return q, rot


def perto(a, b, tol=1e-6):
    return math.hypot(a.x() - b.x(), a.y() - b.y()) < tol


canvas.setMapTool(desenhar)
desenhar.pts = [P(8, -10)]
desenhar.tipo = POLIGONO

# 1) Perpendicular: do último ponto (8,-10) sobre o lado A, pé em (2,4; 1,2)
q, rot = resolver_desenho(P(2.6, 1.0))
print('1) perpendicular:', rot, q.toString(3))
assert rot == 'Perpendicular (Lotes)' and perto(q, P(2.4, 1.2)), (rot, q.toString())

# o que já existia continua: guia x borda, meio do lado, deslizar na guia
desenhar.pts = [P(8, -10), P(8, -5)]           # continuação vertical x = 8 cruza o lado A em (8, 4)
q, rot = resolver_desenho(P(8.3, 4.2))
assert rot == 'Continuação × Lotes' and perto(q, P(8, 4)), (rot, q.toString())
q, rot = resolver_desenho(P(10.3, 5.1))
assert rot == 'Meio do lado (Lotes)' and perto(q, P(10, 5)), (rot, q.toString())
q, rot = resolver_desenho(P(8.4, -15))
assert rot == 'Continuação' and abs(q.x() - 8) < 1e-9, (rot, q.toString())
desenhar.pts = [P(8, -10)]
print('0) guia × borda, meio do lado e continuação: ok')

# 2) parar o mouse sobre o lado B pega o lado (pelo tempo, como no AutoCAD) -> paralela pelo último ponto
desenhar.canvasMoveEvent(evento(P(17.5, 17.5)))
esperar(700)
print('2) lados pegos:', [(a.toString(1), b.toString(1)) for a, b, _n in desenhar.adquiridos])
assert len(desenhar.adquiridos) == 1 and desenhar.rb_adq.numberOfVertices() == 2
q, rot = resolver_desenho(P(5.8, -2.5))
d = abs((q.x() - 8) * 15 - (q.y() + 10) * (-5)) / math.hypot(5, 15)     # distância à paralela por (8,-10)
print('   paralela:', rot, q.toString(3), 'fora da linha: %.6f' % d)
assert rot == 'Paralela (Lotes)' and d < 1e-6

# 3) extensão do lado B, além do vértice (20,10)
q, rot = resolver_desenho(P(21.3, 7.0))
d = abs((q.x() - 20) * 15 - (q.y() - 10) * (-5)) / math.hypot(5, 15)
print('3) extensão:', rot, q.toString(3), 'fora da linha: %.6f' % d)
assert rot == 'Extensão (Lotes)' and d < 1e-6

# 4) interseção aparente: extensão de B x extensão do lado de baixo do lote quadrado (y = 0)
desenhar._seg_espera = (P(40, 0), P(50, 0), 'Lotes')
desenhar._adquirir()
q, rot = resolver_desenho(P(23.5, 0.2))
print('4) aparente:', rot, q.toString(3))
assert rot == 'Interseção aparente (Lotes × Lotes)' and perto(q, P(20 + 10 / 3.0, 0)), (rot, q.toString())

# parar de novo sobre um lado pego solta ele
desenhar._seg_espera = (P(40, 0), P(50, 0), 'Lotes')
desenhar._adquirir()
assert len(desenhar.adquiridos) == 1

# 5) Tab: perto do vértice (0,0) aparecem vértice e bordas; Tab (pelo teclado de verdade) passa para o próximo
q, rot = resolver_desenho(P(0.3, 0.2))
assert rot == 'Vértice' and perto(q, P(0, 0))
QApplication.sendEvent(canvas, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier))
p = desenhar.toMapCoordinates(desenhar._ult_pos)
q2, rot2, _ = desenhar._resolver_desenho(p, desenhar._guias_todas())
print('5) Tab:', rot, '->', rot2, '|', desenhar._tab_info)
assert desenhar._tab == 1 and not perto(q2, q) and desenhar._tab_info.startswith('Tab 2 de ')
desenhar.canvasMoveEvent(evento(P(3, 3)))          # andou: o Tab volta ao começo
q, rot = resolver_desenho(P(0.3, 0.2))
assert rot == 'Vértice' and desenhar._tab == 0

# 6) F3 desliga as aderências a objetos (as guias continuam)
ader.alternar_geral()
q, rot = resolver_desenho(P(0.3, 0.2))
print('6) F3 desligado:', repr(rot))
assert rot != 'Vértice' and not ader.ligada('perpendicular') and ader.ligada('guias')
QApplication.sendEvent(canvas, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F3, Qt.KeyboardModifier.NoModifier))
assert ader.geral, 'F3 dentro da ferramenta liga de novo'

# 6b) F3 do QGIS ("Selecionar por valor"): dentro da ferramenta fica com as aderências, fora dela é do QGIS
from qgis.PyQt.QtTest import QTest
sel_valor = QAction('Selecionar feições por valor', janela)
sel_valor.setShortcut('F3')
janela.addAction(sel_valor)
abriu = []
sel_valor.triggered.connect(lambda *_: abriu.append(1))
janela.activateWindow()
canvas.setFocus()
app.processEvents()
QTest.keyClick(canvas, Qt.Key.Key_F3)
print('6b) F3 com a ferramenta ativa: aderências %s, Selecionar por valor %s'
      % ('ligadas' if ader.geral else 'desligadas', 'abriu' if abriu else 'não abriu'))
assert not ader.geral and not abriu
QTest.keyClick(canvas, Qt.Key.Key_F3)
assert ader.geral and not abriu
canvas.unsetMapTool(desenhar)
QTest.keyClick(canvas, Qt.Key.Key_F3)
print('    F3 sem a ferramenta: Selecionar por valor %s' % ('abriu' if abriu else 'não abriu'))
assert abriu and ader.geral
canvas.setMapTool(desenhar)
janela.removeAction(sel_valor)

# 7) janela: desmarcar Perpendicular vale na hora e fica salvo
ader.abrir()
ader.dlg.caixas['perpendicular'].setChecked(False)
q, rot = resolver_desenho(P(2.6, 1.0))
print('7) sem perpendicular:', rot)
assert rot != 'Perpendicular (Lotes)' and QgsSettings().value('FerramentasSolo/aderencias/perpendicular', type=bool) is False
assert Aderencias(iface, meio).marcada('perpendicular') is False
ader.dlg.caixas['perpendicular'].setChecked(True)
meio.alternar()                                    # botão P da barra: a janela acompanha
assert ader.dlg.caixas['meio'].isChecked() == meio.ligado
meio.alternar()
desenhar.cancelar()
assert desenhar.adquiridos == [] and desenhar.rb_adq.numberOfVertices() == 0, 'Esc solta os lados pegos'

# 8) mover vértice: perpendicular a partir do vizinho (31,20) sobre o lado B do lote
canvas.setMapTool(mover)
mover.canvasMoveEvent(evento(P(25, 20)))
press = evento(P(25, 20))
mover.canvasPressEvent(QgsMapMouseEvent(canvas, QEvent.Type.MouseButtonPress, press.pos(), Qt.MouseButton.LeftButton,
                                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
assert mover.sel is not None and len(mover.sel['refs']) == 2
mover.canvasMoveEvent(evento(P(18.3, 15.8)))
p = mover.toMapCoordinates(mover._ult_pos)
q, rot, _ = mover._resolver_sel(p)
print('8) mover:', rot, q.toString(3))
assert rot == 'Perpendicular (Lotes)' and perto(q, P(18.1, 15.7)), (rot, q.toString())
# e o lado pego vira paralela pelos vizinhos do vértice
mover._seg_espera = (P(20, 10), P(15, 25), 'Lotes')
mover._adquirir()
nomes = [g.rotulo for g in mover.com_adquiridas(mover.sel['guias'], mover.sel['refs'])]
assert nomes.count('Paralela (Lotes)') == 2 and 'Extensão (Lotes)' in nomes
mover.cancelar()
assert mover.adquiridos == []

# 9) o complemento inteiro: botão na barra (clique = F3, seta = janela) e descarregar
import ferramentas_solo
iface.addToolBar.side_effect = lambda titulo: janela.addToolBar(titulo)
plug = ferramentas_solo.classFactory(iface)
plug.initGui()
acao = [a for a in plug.toolbar.actions() if a.objectName() == 'mFerramentasSoloAderencias'][0]
botao = plug.toolbar.widgetForAction(acao)
assert acao.isCheckable() and botao.menu() is not None and acao.shortcut().toString() == ''   # F3 é do QGIS
assert all(f.ader is plug.aderencias for f in plug.ferramentas)
nomes = [a.objectName() for a in plug.toolbar.actions()]
assert nomes.index('mFerramentasSoloAderencias') == nomes.index('mFerramentasSoloMeioLado') + 1
plug.unload()
print('9) botão na barra e descarregar: ok')

print('OK - aderências estilo AutoCAD')
