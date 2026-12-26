"""Testes das correções 1 a 16 da auditoria de 26/12/2026 (cada parte leva o número da correção).

Rodar na raiz do repositório (fica fora do zip do complemento):
    "C:\\Program Files\\QGIS 3.44.12\\bin\\python-qgis-ltr.bat" testes\\teste_correcoes_auditoria.py
"""
import ast, glob, importlib, os, pathlib, sqlite3, sys, tempfile, time
from unittest import mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from qgis.PyQt.QtCore import QCoreApplication, QSettings, Qt
from qgis.core import (NULL, QgsApplication, QgsFeature, QgsGeometry, QgsProcessingException, QgsProcessingFeedback,
                       QgsProject, QgsVectorFileWriter, QgsVectorLayer)

app = QgsApplication([], True)
app.initQgis()
QCoreApplication.setOrganizationName('teste_ferramentas_solo')   # preferências do teste longe das do QGIS
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, tempfile.mkdtemp())
sys.path.append(os.path.join(QgsApplication.prefixPath(), 'python', 'plugins'))
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODIGO = os.path.join(RAIZ, 'codigo')
sys.path[:0] = [CODIGO, RAIZ]
from processing.core.Processing import Processing
Processing.initialize()
import processing
from ferramentas_solo.processamento.provider import ProvedorSolo

provedor = ProvedorSolo()  # guardar a referência, senão o Python descarta o provedor
QgsApplication.processingRegistry().addProvider(provedor)
projeto = QgsProject.instance()
iface = mock.MagicMock(); iface.mainWindow.return_value = None


def camada(nome, tipo='Polygon', campos='', crs='EPSG:31983'):
    return QgsVectorLayer(f'{tipo}?crs={crs}{campos}', nome, 'memory')


def add(lyr, *linhas):
    fs = []
    for attrs, wkt in linhas:
        f = QgsFeature(lyr.fields()); f.setAttributes(attrs); f.setGeometry(QgsGeometry.fromWkt(wkt)); fs.append(f)
    assert lyr.dataProvider().addFeatures(fs)[0]


def ret(x, y, larg=10, alt=10):
    return f'Polygon(({x} {y},{x + larg} {y},{x + larg} {y + alt},{x} {y + alt},{x} {y}))'


def gpkg(lyr):
    """A mesma camada, gravada num GeoPackage novo e aberta de lá."""
    arq = os.path.join(tempfile.mkdtemp(), 'dados.gpkg')
    op = QgsVectorFileWriter.SaveVectorOptions(); op.driverName = 'GPKG'; op.layerName = lyr.name()
    QgsVectorFileWriter.writeAsVectorFormatV3(lyr, arq, projeto.transformContext(), op)
    return QgsVectorLayer(f'{arq}|layername={lyr.name()}', lyr.name(), 'ogr')


def rodar(alg, **parametros):
    """O que a ferramenta escreveu; se ela recusou, o motivo."""
    fb = QgsProcessingFeedback()
    try:
        processing.run('ferramentas_solo:' + alg, parametros, feedback=fb)
    except QgsProcessingException as e:
        return 'RECUSOU: ' + str(e)
    return fb.textLog()


# ---- 1. Append: lote em graus cai no lugar certo da camada UTM; com o SRC errado, nada é gravado
alvo, graus, errada = camada('alvo'), camada('graus', crs='EPSG:4674'), camada('errada', crs='EPSG:4674')
add(graus, ([], ret(-46.469, -23.503, 0.0001, 0.0001)))
add(errada, ([], ret(350000, 7400000)))          # coordenadas UTM com o SRC em graus
rodar('appendfeaturestolayer', SOURCE_LAYER=graus, TARGET_LAYER=alvo, ACTION_ON_DUPLICATE=0)
p = next(alvo.getFeatures()).geometry().centroid().asPoint()
assert abs(p.x() - 350000) < 200 and abs(p.y() - 7400000) < 200, p.toString()
r = rodar('appendfeaturestolayer', SOURCE_LAYER=errada, TARGET_LAYER=alvo, ACTION_ON_DUPLICATE=0)
assert 'Nada foi gravado' in r and alvo.featureCount() == 1 and not alvo.isEditable(), r

# ---- 2. QGIS 4: o complemento carrega, e nenhum nome do Qt está na forma antiga (Qt.UserRole), que lá não existe
importlib.import_module('ferramentas_solo.plugin')
antigos = []
for arq in glob.glob(os.path.join(CODIGO, '**', '*.py'), recursive=True):
    arvore = ast.parse(pathlib.Path(arq).read_text(encoding='utf-8'))
    qt = {n.asname or n.name: getattr(importlib.import_module(i.module), n.name, None) for i in ast.walk(arvore)
          if isinstance(i, ast.ImportFrom) and (i.module or '').startswith('qgis.PyQt') for n in i.names}
    qt.pop('QVariant', None)                     # os nomes de QVariant o QGIS 4 manteve
    em_try = {id(n) for t in ast.walk(arvore) if isinstance(t, ast.Try)
              for b in t.body + t.handlers for n in ast.walk(b)}
    for n in ast.walk(arvore):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in qt and id(n) not in em_try:
            # no Qt5 a forma antiga é um número solto na classe; no Qt6 ela não existe
            if isinstance(getattr(qt[n.value.id], n.attr, 0), int):
                antigos.append(f'{os.path.relpath(arq, CODIGO)}:{n.lineno} {n.value.id}.{n.attr}')
assert not antigos, antigos
# lá o resultado do Exportar DXF não é número: comparado com 0, avisava erro com o arquivo certo
from ferramentas_solo.dxf import exportador

lote = camada('lote')
add(lote, ([], ret(0, 0)))
lote.selectAll()
iface.activeLayer.return_value = lote
pasta = tempfile.mkdtemp()
with mock.patch.object(exportador, 'OUTPUT_DIR', pasta), \
        mock.patch.object(exportador, 'OUTPUT_FILE', os.path.join(pasta, 'x.dxf')):
    exportador.exportar_selecao(iface)
aviso = iface.messageBar().pushMessage.call_args[0][1]
assert 'com sucesso' in aviso, aviso

# ---- 3. Backup: a camada vai inteira, mesmo com filtro ligado
from ferramentas_solo.backup.plugin import BackupCamadas

base = camada('Lotes', campos='&field=setor:string')
add(base, *[([str(i % 10)], ret(0, 0)) for i in range(100)])
lotes = gpkg(base)
assert lotes.setSubsetString("\"setor\" = '3'") and lotes.featureCount() == 10
projeto.addMapLayer(lotes)
assert projeto.write(os.path.join(tempfile.mkdtemp(), 'proj.qgz'))
backup = BackupCamadas(iface)
backup.run()
limite = time.time() + 60
while backup.task is not None and time.time() < limite:
    app.processEvents(); time.sleep(0.05)
salvo = iface.messageBar().pushSuccess.call_args[0][1].split('Backup salvo em ')[1]
n = sqlite3.connect(salvo).execute('select count(*) from "Lotes"').fetchone()[0]
assert n == 100 and lotes.featureCount() == 10, (n, lotes.featureCount())      # o filtro do projeto fica como estava
projeto.clear()

# ---- 4. Quadras: a de mesmo número em outro lugar fica quieta; a que está sem desenho é preenchida
quadras = camada('Quadras', campos='&field=quadra:string&field=uuid:string')
add(quadras, (['5', 'setor A'], ret(350000, 7400000, 100, 100)), (['6', 'sem desenho'], ''))
lotes = camada('Lotes', campos='&field=quadra:string')
add(lotes, (['5'], ret(360000, 7405000)), (['6'], ret(360100, 7405000)))
rodar('gerar_atualizar_quadras', LOTES=lotes, CAMPO_LOTE='quadra', QUADRAS=quadras, CAMPO_QUADRA='quadra', SALVAR=False)
r = {(f['quadra'], round(f.geometry().boundingBox().xMinimum())): f['uuid'] for f in quadras.getFeatures()}
assert set(r) == {('5', 350000), ('5', 360000), ('6', 360100)}, r
assert r['5', 350000] == 'setor A' and r['6', 360100] == 'sem desenho' and r['5', 360000] not in ('setor A', NULL), r

# ---- 5. Puxar Campo por Interseção: não escreve por cima, não vale só encostar, linha conta pelo comprimento
setores = camada('Setores', campos='&field=setor:string')
add(setores, (['1'], ret(0, 0, 1, 10)), (['2'], ret(1, 0, 99, 10)))
lotes = camada('lotes', campos='&field=setor:string')
add(lotes, (['digitado'], ret(50, 0)), (['digitado'], ret(100, 0)))            # dentro do 2; só encosta no 2
eixo = camada('eixo', 'LineString', '&field=setor:string')
add(eixo, ([None], 'LineString(0 5, 100 5)'))                                  # 1 m no setor 1 e 99 m no 2
params = dict(SOURCE_LAYER=setores, SOURCE_FIELD='setor', TARGET_FIELD='setor')
r = rodar('puxar_campo_intersecao_maior_area', DEST_LAYERS=[lotes], MODE=0, **params)
assert r.startswith('RECUSOU') and [f['setor'] for f in lotes.getFeatures()] == ['digitado'] * 2, r
rodar('puxar_campo_intersecao_maior_area', DEST_LAYERS=[lotes, eixo], MODE=1, **params)
assert [f['setor'] for f in lotes.getFeatures()] == ['2', 'digitado'], [f['setor'] for f in lotes.getFeatures()]
assert next(eixo.getFeatures())['setor'] == '2', next(eixo.getFeatures())['setor']

# ---- 6. Beiral: o segundo clique é recusado e o Restaurar volta aos 100 m², mesmo salvando só depois do desconto
from ferramentas_solo.beiral import historico, plugin as B

historico._arquivo = lambda pasta=tempfile.mkdtemp(): os.path.join(pasta, 'h.sqlite')    # não o de verdade


def edificacao(*lotes):
    """Projeto com essas camadas de lotes, uma edificação de 100 m² ativa e a camada de beiral."""
    projeto.clear()
    edif, beirais = (camada(n, campos='&field=uuid:string') for n in ('1 pav', '1 pav beiral'))
    projeto.addMapLayers([*lotes, edif, beirais])
    iface.activeLayer.return_value = edif
    return edif, beirais


def lote_grande(x=100):
    lyr = camada('Lotes')
    add(lyr, ([], f'Polygon(({x} 100,140 100,140 140,{x} 140,{x} 100))'))
    return lyr


def clicar(botao, edif):
    edif.selectAll()
    with mock.patch.object(B, 'QMessageBox') as caixa:
        caixa.question.return_value = B.BTN_SIM
        getattr(B.DescontoBeiralPlugin(iface), botao)()
    assert not caixa.critical.called, caixa.critical.call_args
    return round(next(edif.getFeatures()).geometry().area(), 2)


for ja_salva in (True, False):
    edif, beirais = edificacao(lote_grande())
    edif.startEditing()
    f = QgsFeature(edif.fields()); f.setAttributes(['u1']); f.setGeometry(QgsGeometry.fromWkt(ret(110, 110)))
    edif.addFeature(f)
    if ja_salva:
        assert edif.commitChanges(False)
    areas = [clicar('run', edif), clicar('run', edif)]
    assert edif.commitChanges() and beirais.commitChanges()
    areas += [clicar('run', edif), clicar('restaurar', edif)]
    assert areas == [77.44, 77.44, 77.44, 100.0], (ja_salva, areas)

# ---- 7. Puxar Valor por Chave: número grande chega inteiro; o que não cabe e a chave repetida ficam fora, com aviso
origem = camada('origem', 'None', '&field=k:double&field=v:string')            # chave 1.0 na origem = '1' no destino
add(origem, *[([k, v], '') for k, v in ((1, '12345678901234567'), (2, 'S/N'), (3, '1.234,56'), (4, '10'), (4, '20'),
                                        (5, '30'), (5, '30'), (6, None))])
destino = camada('destino', 'None', '&field=k:string&field=grande:int8&field=pequeno:integer')
add(destino, *[([str(k), 77, 77], '') for k in range(1, 7)])
params = dict(CAMADA_DESTINO=destino, CAMPO_CHAVE_DESTINO='k', CAMADA_ORIGEM=origem, CAMPO_CHAVE_ORIGEM='k',
              CAMPO_FONTE_VALOR='v', SOMENTE_SELECIONADAS_DESTINO=False)
for campo, primeiro in (('grande', 12345678901234567), ('pequeno', 77)):       # o 1º não cabe no campo pequeno
    r = rodar('transferir_valores_tabelas_camadas', CAMPO_RECEBER_VALOR=campo, APENAS_SELECAO=False, **params)
    valores = [f[campo] for f in destino.getFeatures()]
    assert valores == [primeiro, 77, 77, 77, 30, NULL], valores
    assert 'se repete na origem' in r and 'não cabe no campo' in r and 'S/N' in r, r
destino.removeSelection()
rodar('transferir_valores_tabelas_camadas', CAMPO_RECEBER_VALOR='grande', APENAS_SELECAO=True, **params)
assert destino.selectedFeatureCount() == 6, destino.selectedFeatureCount()     # só selecionar: a repetida entra

# ---- 8. Atualizador Geocodificação: o que não cabe no campo entra como erro, e a camada salva
from ferramentas_solo.geocodificacao import atualizador as A

pontos = camada('pontos', 'Point', '&field=nome:string&field=numero:integer&field=valor:double')
add(pontos, *[([nome, 77, 7.5], 'Point(1 1)') for nome in ('S/N', '12', None)])
projeto.addMapLayer(pontos)
iface.activeLayer.return_value = pontos
with mock.patch.object(A, 'QMessageBox') as caixa, \
        mock.patch.object(A.AtualizadorDialog, 'target_layer', lambda self: pontos), \
        mock.patch.object(A.AtualizadorDialog, 'rules',
                          lambda self: [{'field': c, 'expression': '"nome"'} for c in ('numero', 'valor')]):
    caixa.question.return_value = A.SIM
    janela = A.AtualizadorDialog(iface)
    janela.selected_only.setChecked(False)
    janela.execute_rules()
assert 'Erros de expressão/campo: 2' in caixa.information.call_args[0][2], caixa.information.call_args
assert pontos.commitChanges(), pontos.commitErrors()
r = [(f['numero'], f['valor']) for f in pontos.getFeatures()]
assert r == [(77, 7.5), (12, 12.0), (NULL, NULL)], r

# ---- 9. Importar CAD: lado em arco entra curvo, polígono que se cruza é avisado, texto vem sem os códigos
import ezdxf
from ferramentas_solo.dxf import logic

doc = ezdxf.new(); msp = doc.modelspace()
arco = [(0, 0, 0), (10, 0, 0), (10, 20, 1), (0, 20, 0)]                        # 200 m² mais meio círculo de raio 5
msp.add_lwpolyline(arco, format='xyb', close=True, dxfattribs={'layer': 'LOTE'})
msp.add_lwpolyline(arco, format='xyb', dxfattribs={'layer': 'EIXO'})
cruzado = msp.add_lwpolyline([(50, 0), (60, 10), (60, 0), (50, 10)], close=True)
msp.add_mtext(r'{\fArial|b1|i0;LOTE 12}\P\H2.5x;QUADRA 3')
msp.add_text('%%uRUA%%u')
dxf = os.path.join(tempfile.mkdtemp(), 'teste.dxf'); doc.saveas(dxf)


def importar(funcao):
    projeto.clear()
    r = funcao(dxf, logic.FeedbackSimples(), logic.Destino('memoria'))
    return r, [f for lyr in projeto.mapLayers().values() for f in lyr.getFeatures()]


r, pol = importar(logic.importar_poligonos)
assert [f['Layer_CAD'] for f in pol] == ['LOTE'] and abs(pol[0]['area'] - 239.27) < 0.1, [f['area'] for f in pol]
assert '1 polígono(s)' in r and cruzado.dxf.handle in r, r
r, lin = importar(logic.importar_linhas)                                       # 10 + 20 + meia volta de 15,7
assert [round(f.geometry().length(), 1) for f in lin] == [45.7], [f.geometry().length() for f in lin]
assert sorted(f['Texto'] for f in importar(logic.importar_textos)[1]) == ['LOTE 12 QUADRA 3', 'RUA']

# ---- 10. Remover Filetes: o polígono que se divide vira dois lotes com uuid diferente
from ferramentas_solo.filetes import plugin as F

edif = camada('edif', campos='&field=uuid:string&field=insc:string')           # dois blocos e um filete de 2 cm
add(edif, (['u1', '001'], 'Polygon((0 0,10 0,10 5,20 5,20 0,30 0,30 10,20 10,20 5.02,10 5.02,10 10,0 10,0 0))'))
iface.activeLayer.return_value = edif
with mock.patch.object(F.DialogoFiletes, 'exec', lambda self: F.ACEITO), \
        mock.patch.object(F.DialogoFiletes, 'exec_', lambda self: F.ACEITO, create=True):
    F.RemoverFiletes(iface).run()
r = [(f['uuid'], f['insc'], round(f.geometry().area())) for f in edif.getFeatures()]
assert len({u for u, _, _ in r} - {NULL}) == 2 and 'u1' in {u for u, _, _ in r}, r
assert [x[1:] for x in r] == [('001', 100)] * 2, r

# ---- 11. Append: se o banco recusa no meio, o aviso não diz que nada foi gravado
base = camada('base', campos='&field=k:string&field=v:string')
add(base, (['a', 'velho'], ret(0, 0)), (['b', 'unico'], ret(20, 0)))
banco = gpkg(base)
con = sqlite3.connect(banco.source().split('|')[0])
con.execute('create unique index u on base(v)'); con.commit(); con.close()
origem = camada('origem', campos='&field=k:string&field=v:string')
add(origem, (['a', 'novo'], ret(0, 0)), (['c', 'unico'], ret(40, 0)))          # atualiza a "a"; a "c" o banco recusa
r = rodar('appendfeaturestolayer', SOURCE_LAYER=origem, SOURCE_FIELD='k', TARGET_LAYER=banco, TARGET_FIELD='k',
          ACTION_ON_DUPLICATE=2)
gravado = {f['k']: f['v'] for f in QgsVectorLayer(banco.source(), 'x', 'ogr').getFeatures()}
assert gravado == {'a': 'novo', 'b': 'unico'}, gravado                         # foi pela metade mesmo
assert 'uma parte pode ter sido gravada' in r and 'nenhuma feição' not in r, r

# ---- 12. Beiral com duas camadas "Lotes" diferentes para e avisa; a mesma camada aberta duas vezes continua valendo
edif, _ = edificacao(lote_grande(), lote_grande(110))
add(edif, (['u1'], ret(110, 110)))
iface.reset_mock()
assert clicar('run', edif) == 100.0 and not edif.isEditable()
aviso = iface.messageBar().pushMessage.call_args[0][1]
assert "Ha 2 camadas 'Lotes'" in aviso, aviso
lotes = gpkg(lote_grande())
edif, _ = edificacao(lotes, QgsVectorLayer(lotes.source(), 'Lotes', 'ogr'))
add(edif, (['u1'], ret(110, 110)))
assert clicar('run', edif) == 77.44

# ---- 13. Relatório: duas camadas "Lotes" contam separado; CSV que já existe só é substituído com a resposta "sim"
from ferramentas_solo.relatorio import exportar, plugin as R

projeto.clear()
for n in (3, 5):
    lyr = camada('Lotes', campos='&field=user:string&field=created_at:string')
    add(lyr, *[(['ana', '2026-11-10'], ret(0, 0))] * n)
    projeto.addMapLayer(lyr)
iface.activeLayer.return_value = lyr
rel = R.DialogoRelatorio(iface)
for i in range(rel.lista.count()):
    rel.lista.item(i).setCheckState(Qt.CheckState.Checked)
rel.cb_user.setCurrentText('user'); rel.cb_data.setCurrentText('created_at')
rel.gerar()
r = dict(zip(exportar.cabecalho_resumo(rel.res), exportar.linhas_resumo(rel.res)[0]))
assert sorted((r['Lotes'], r['Lotes_2'])) == [3, 5], r

csv = os.path.join(tempfile.mkdtemp(), 'prod.csv')
resumo = pathlib.Path(csv.replace('.csv', '_resumo.csv'))
resumo.write_text('de outubro')
for resposta in ('No', 'Yes'):
    with mock.patch.object(R, 'QMessageBox') as caixa, mock.patch.object(R, 'QFileDialog') as salvar, \
            mock.patch.object(os, 'startfile', create=True):                   # no Windows abriria o Excel
        salvar.getSaveFileName.return_value = (csv, 'CSV (*.csv)')
        caixa.question.return_value = getattr(caixa.StandardButton, resposta)
        rel.exportar()
    assert resumo.name in caixa.question.call_args[0][2], caixa.question.call_args
    assert (resumo.read_text(encoding='utf-8-sig') == 'de outubro') == (resposta == 'No'), resposta

# ---- 14. Comparar Camadas: chave vazia não é igual a chave vazia
from ferramentas_solo.processamento.algoritmos import comparar_e_selecionar as C

origem, destino = (camada(n, 'None', '&field=k:string') for n in ('origem', 'destino'))
add(origem, *[([k], '') for k in ('a', 'z', None, '')])
add(destino, *[([k], '') for k in ('a', None, '')])
with mock.patch.object(C, 'iface', iface):
    for iguais, esperado in ((True, ['a']), (False, ['', 'None', 'z'])):
        rodar('selecao_dinamica_camadas', CAMADA_ORIGEM=origem, CAMPO_ORIGEM='k', CAMADA_DESTINO=destino,
              CAMPO_DESTINO='k', APENAS_CORRESPONDENTES=iguais)
        r = sorted('None' if f['k'] == NULL else f['k'] for f in origem.selectedFeatures())
        assert r == esperado, (iguais, r)

# ---- 15. Testadas e Quadras recusam camada em graus, dizendo o motivo
lotes = camada('Lotes', campos='&field=quadra:string', crs='EPSG:4674')
add(lotes, (['1'], ret(-46.469, -23.503, 0.0001, 0.0001)))
vias = camada('vias', 'LineString', '&field=nome:string', crs='EPSG:4674')
add(vias, (['Rua A'], 'LineString(-46.47 -23.50305, -46.468 -23.50305)'))
for r in (rodar('calcular_testadas_logradouro_colineares', INPUT_LOTES=lotes, INPUT_VIAS=vias, TOLERANCIA=15.0,
                ANGULO_MAX=20.0, OUTPUT='memory:', OUTPUT_LINHAS='memory:'),
          rodar('gerar_atualizar_quadras', LOTES=lotes, CAMPO_LOTE='quadra', SAIDA='memory:')):
    assert r.startswith('RECUSOU') and 'graus' in r, r

# ---- 16. Publicar de outro ramo: o endereço do download é sempre o do main
from gerar_plugins_xml import url_github

clone = pathlib.Path(tempfile.mkdtemp())
(clone / '.git').mkdir()
(clone / '.git' / 'config').write_text('[remote "origin"]\n\turl = https://github.com/dono/repo.git\n')
(clone / '.git' / 'HEAD').write_text('ref: refs/heads/outro-ramo\n')
assert url_github(clone) == 'https://raw.githubusercontent.com/dono/repo/main/', url_github(clone)

print('OK')
