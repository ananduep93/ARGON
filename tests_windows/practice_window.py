"""A small chat window to practise on. It writes down everything that happens to it."""

import json
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QCheckBox, QFormLayout, QLabel, QLineEdit, QListWidget, QPushButton, QWidget

record = Path(sys.argv[1])
state = {"sent": [], "deleted": 0, "searched": "", "opened": "", "alerts": False}


def note(**changes):
    state.update(changes)
    record.write_text(json.dumps(state, ensure_ascii=False), "utf-8")


qt = QApplication(sys.argv)
window = QWidget(windowTitle="Practice Chat")
form = QFormLayout(window)
search, message, password = QLineEdit(), QLineEdit(), QLineEdit(echoMode=QLineEdit.EchoMode.Password)
people, send, delete, alerts = QListWidget(), QPushButton("Send"), QPushButton("Delete chat"), QCheckBox("Alerts")
status = QLabel("No chat open")
people.addItems(["Arun", "Meera", "Amma"])
for name, box in (("Search", search), ("Type a message", message), ("Password", password), ("Chats", people)):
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
window.resize(520, 460)
window.show()
window.activateWindow()
qt.exec()
