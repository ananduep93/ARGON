"""A small chat window to practise on. It writes down everything that happens to it."""

import json
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QCheckBox, QFormLayout, QLabel, QLineEdit, QListWidget, QPushButton, QTextEdit, QWidget

record = Path(sys.argv[1])
state = {"sent": [], "deleted": 0, "searched": "", "opened": "", "alerts": False, "pasted": []}


def note(**changes):
    state.update(changes)
    record.write_text(json.dumps(state, ensure_ascii=False), "utf-8")


class Page(QTextEdit):
    """Takes a pasted picture, like Word or a chat box does."""

    def canInsertFromMimeData(self, source):
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source.hasImage():
            note(pasted=[source.imageData().width(), source.imageData().height()])
        else:
            super().insertFromMimeData(source)


qt = QApplication(sys.argv)
window = QWidget(windowTitle="Practice Chat")
form = QFormLayout(window)
search, message, password = QLineEdit(), QLineEdit(), QLineEdit(echoMode=QLineEdit.EchoMode.Password)
people, page, send, delete, alerts = QListWidget(), Page(), QPushButton("Send"), QPushButton("Delete chat"), QCheckBox("Alerts")
status = QLabel("No chat open")
people.addItems(["Arun", "Meera", "Amma"])
for name, box in (("Search", search), ("Type a message", message), ("Password", password), ("Chats", people), ("Page", page)):
    box.setAccessibleName(name)
    form.addRow(name, box)
for part in (send, delete, alerts, status):
    form.addRow(part)
search.returnPressed.connect(lambda: (note(searched=search.text()), status.setText(f"Results for {search.text()}")))


def opened(item):
    note(opened=item.text())
    status.setText(f"Chat with {item.text()}")


def sent():
    note(sent=[*state["sent"], message.text()])
    status.setText("Message sent")
    message.clear()


people.currentItemChanged.connect(lambda item, _: opened(item))
send.clicked.connect(sent)
message.returnPressed.connect(sent)
delete.clicked.connect(lambda: note(deleted=state["deleted"] + 1))
alerts.toggled.connect(lambda on: note(alerts=on))
note()
page.setFixedHeight(60)
window.resize(520, 520)
window.show()
window.activateWindow()
qt.exec()
