# -*- coding: utf-8 -*-
"""Aderências estilo AutoCAD (OSNAP) das ferramentas de mover/criar vértice e desenhar.

Cada aderência liga/desliga numa janela (como o "Drafting Settings" do AutoCAD) e fica salva.
O botão da barra liga/desliga todas de uma vez; a seta ao lado abre a janela.
Dentro das ferramentas: F3 liga/desliga (fora delas o F3 continua sendo o "Selecionar por valor" do
QGIS), Tab alterna entre os pontos sob o cursor, SHIFT deixa livre.
Extensão e Paralelo: pare o mouse ~meio segundo sobre um lado para "pegá-lo"; pare de novo para soltar.
"""
import os

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (QCheckBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QMenu, QPushButton,
                                 QToolButton, QVBoxLayout)
try:
    from qgis.PyQt.QtWidgets import QAction          # Qt5
except ImportError:
    from qgis.PyQt.QtGui import QAction              # Qt6
from qgis.core import QgsSettings

CHAVE = "FerramentasSolo/aderencias/"
TITULO = "Aderências (estilo AutoCAD)"
ICONE = os.path.join(os.path.dirname(__file__), "icons", "aderencias.svg")

# (chave, texto, dica) — "meio" é o mesmo botão de Aderência no meio do lado da barra
OBJETOS = [
    ("vertice", "Vértice (ponto final)", "Gruda nos vértices de todas as camadas visíveis."),
    ("meio", "Meio do lado  (tecla P)", "Gruda no ponto médio de cada lado."),
    ("intersecao", "Interseção  (tecla I)", "Cruzamento das guias com as bordas e das bordas entre si."),
    ("borda", "Borda (mais próximo)", "Gruda no ponto mais próximo da borda."),
    ("extensao", "Extensão", "Pare o mouse sobre um lado: aparece o prolongamento dele. "
                             "O cruzamento de dois prolongamentos é a interseção aparente."),
    ("perpendicular", "Perpendicular", "O lado novo cai em 90° sobre a borda de outra feição."),
    ("paralelo", "Paralelo", "Pare o mouse sobre um lado: o lado novo pode seguir paralelo a ele."),
]
RASTREIO = [
    ("guias", "Guias de 0° e 90° (rastreamento polar)  (tecla G)", "Continuação, 90° e extensões dos lados vizinhos."),
    ("g45", "Guias de 45°  (tecla 4)", "Guias de 45° e 135°."),
]


def _popup():
    try:
        return QToolButton.ToolButtonPopupMode.MenuButtonPopup
    except AttributeError:
        return QToolButton.MenuButtonPopup


class Aderencias:
    """Estado das aderências (salvo nas configurações do QGIS)."""

    def __init__(self, iface=None, meio=None):
        self.iface = iface
        self.meio = meio            # AderenciaMeio: o "Meio do lado" é o mesmo botão da barra
        s = QgsSettings()
        self.geral = s.value(CHAVE + "ligado", True, type=bool)
        self.estado = {k: s.value(CHAVE + k, True, type=bool)
                       for k, _t, _d in OBJETOS + RASTREIO if k != "meio"}
        self.acao = self.menu = self.dlg = None
        self.ao_mudar = []          # chamados depois de qualquer mudança (as ferramentas se redesenham)

    # ---------- consulta ----------
    def marcada(self, chave):
        """Caixa marcada na janela (sem olhar o liga/desliga geral)."""
        if chave == "meio":
            return self.meio is not None and self.meio.ligado
        return self.estado.get(chave, True)

    def ligada(self, chave):
        """Vale agora: as guias não dependem do F3; as aderências a objetos sim."""
        if chave in ("guias", "g45"):
            return self.marcada(chave)
        return self.geral and self.marcada(chave)

    # ---------- mudança ----------
    def definir(self, chave, valor):
        valor = bool(valor)
        if chave == "meio":
            if self.meio is not None and self.meio.ligado != valor:
                self.meio.alternar()
        else:
            self.estado[chave] = valor
            QgsSettings().setValue(CHAVE + chave, valor)
        self._mudou()

    def alternar(self, chave):
        self.definir(chave, not self.marcada(chave))
        return self.marcada(chave)

    def definir_geral(self, valor):
        if self.acao is not None and self.acao.isChecked() != bool(valor):
            self.acao.setChecked(bool(valor))     # dispara _ao_alternar
        else:
            self._ao_alternar(valor)

    def alternar_geral(self):
        """F3: inverte e devolve o novo estado."""
        self.definir_geral(not self.geral)
        return self.geral

    def _ao_alternar(self, marcado):
        self.geral = bool(marcado)
        QgsSettings().setValue(CHAVE + "ligado", self.geral)
        if self.iface is not None:
            self.iface.statusBarIface().showMessage(
                "Aderências %s (F3)" % ("LIGADAS" if self.geral else "DESLIGADAS"), 3000)
        self._mudou()

    def _mudou(self):
        if self.acao is not None:
            self.acao.setToolTip("%s: %s\nClique liga/desliga todas (F3 dentro das ferramentas) · seta: configurar\n"
                                 "Tab alterna entre os pontos sob o cursor · SHIFT deixa livre"
                                 % (TITULO, "Ligadas" if self.geral else "Desligadas"))
        if self.dlg is not None:
            self.dlg.atualizar()
        for f in list(self.ao_mudar):
            try:
                f()
            except RuntimeError:     # ferramenta já descarregada
                self.ao_mudar.remove(f)

    # ---------- botão e janela ----------
    def criar_acao(self, parent):
        self.acao = QAction(QIcon(ICONE), TITULO, parent)
        self.acao.setObjectName("mFerramentasSoloAderencias")
        self.acao.setCheckable(True)
        self.acao.setChecked(self.geral)
        self.acao.toggled.connect(self._ao_alternar)
        self.menu = QMenu(TITULO, parent)
        self.menu.addAction("Configurar aderências...").triggered.connect(self.abrir)
        if self.meio is not None and self.meio.acao is not None:
            self.meio.acao.toggled.connect(lambda _v: self._mudou())   # a janela acompanha o botão P
        self._mudou()
        return self.acao

    def configurar_botao(self, toolbar):
        """Clique = liga/desliga todas, seta = configurar (chamar depois de pôr na barra)."""
        botao = toolbar.widgetForAction(self.acao)
        if isinstance(botao, QToolButton):
            botao.setMenu(self.menu)
            botao.setPopupMode(_popup())

    def abrir(self):
        if self.dlg is None:
            self.dlg = DialogoAderencias(self, self.iface.mainWindow() if self.iface else None)
        self.dlg.atualizar()
        self.dlg.show()
        self.dlg.raise_()

    def remover(self):
        for obj in (self.dlg, self.menu, self.acao):
            if obj is not None:
                try:
                    obj.deleteLater()
                except RuntimeError:
                    pass
        self.dlg = self.menu = self.acao = None
        self.ao_mudar = []


class DialogoAderencias(QDialog):
    """Janela das aderências: cada caixa vale na hora (como no AutoCAD)."""

    def __init__(self, ader, parent=None):
        super().__init__(parent)
        self.ader = ader
        self.setWindowTitle(TITULO)
        lay = QVBoxLayout(self)
        self.geral = QCheckBox("Aderências ligadas  (F3)")
        self.geral.toggled.connect(self.ader.definir_geral)
        lay.addWidget(self.geral)
        self.caixas = {}
        for titulo, itens in (("Aderência a objetos", OBJETOS), ("Rastreamento", RASTREIO)):
            grupo = QGroupBox(titulo)
            g = QVBoxLayout(grupo)
            for chave, texto, dica in itens:
                cb = QCheckBox(texto)
                cb.setToolTip(dica)
                cb.toggled.connect(lambda v, k=chave: self.ader.definir(k, v))
                g.addWidget(cb)
                self.caixas[chave] = cb
            lay.addWidget(grupo)
        ajuda = QLabel("Extensão e Paralelo: pare o mouse cerca de meio segundo sobre um lado para pegá-lo "
                       "(fica destacado em verde); pare de novo para soltar.\n"
                       "Tab alterna entre os pontos sob o cursor · SHIFT desenha livre.")
        ajuda.setWordWrap(True)
        lay.addWidget(ajuda)
        botoes = QHBoxLayout()
        for texto, valor in (("Marcar todas", True), ("Desmarcar todas", False)):
            b = QPushButton(texto)
            b.clicked.connect(lambda _c=False, v=valor: self._todas(v))
            botoes.addWidget(b)
        botoes.addStretch(1)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.close)
        botoes.addWidget(fechar)
        lay.addLayout(botoes)

    def _todas(self, valor):
        for chave, _t, _d in OBJETOS:
            self.ader.definir(chave, valor)

    def atualizar(self):
        for w in [self.geral] + list(self.caixas.values()):
            w.blockSignals(True)
        self.geral.setChecked(self.ader.geral)
        for chave, cb in self.caixas.items():
            cb.setChecked(self.ader.marcada(chave))
            cb.setEnabled(self.ader.geral or chave in ("guias", "g45"))
        for w in [self.geral] + list(self.caixas.values()):
            w.blockSignals(False)
