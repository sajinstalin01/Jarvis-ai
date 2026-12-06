"""Desktop dashboard for measured chat latency, token use and model rates."""
import sqlite3

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)


class ProviderDashboard(QDialog):
    def __init__(self, parent, store):
        super().__init__(parent)
        self.store = store
        self.rows = []
        self.setWindowTitle("AI Provider Latency and Cost")
        self.resize(980, 450)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.period = QComboBox()
        for title, days in (("Today (UTC)", 1), ("Last 7 days (UTC)", 7), ("Last 30 days (UTC)", 30)):
            self.period.addItem(title, days)
        self.period.setCurrentIndex(1)
        bar.addWidget(QLabel("Period"))
        bar.addWidget(self.period)
        bar.addStretch()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        bar.addWidget(refresh)
        layout.addLayout(bar)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        headers = ("Provider / model", "Attempts", "Failed", "Stopped", "Mean latency", "Input tokens",
                   "Output tokens", "Usage coverage", "Est. USD")
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("Usage by provider and model")
        layout.addWidget(self.table)
        detail = QLabel("Latency is the mean elapsed time for completed replies, including streaming. "
                        "Coverage counts attempts with complete input and output token counts. Estimates use the "
                        "current model rates and exclude discounts, taxes, voice services and subscription fees.")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        buttons = QHBoxLayout()
        self.rates = QPushButton("Edit model rates…")
        self.rates.clicked.connect(self.edit_rates)
        buttons.addWidget(self.rates)
        buttons.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.period.currentIndexChanged.connect(self.refresh)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.refresh()

    def selection_changed(self):
        i = self.table.currentRow()
        self.rates.setEnabled(0 <= i < len(self.rows) and self.rows[i]["provider"] != "ollama")

    def refresh(self, *_):
        selected = self.table.currentRow()
        key = tuple(self.rows[selected][k] for k in ("provider", "model")) if 0 <= selected < len(self.rows) else ()
        try:
            self.rows = self.store.summary(self.period.currentData()) if self.store else []
        except sqlite3.Error:
            self.note.setText("Usage history could not be read. Try Refresh.")
            self.selection_changed()
            return
        self.table.setRowCount(len(self.rows))
        priced = 0
        known = 0.0
        next_selection = 0
        for index, row in enumerate(self.rows):
            count, measured = row["attempts"], row["measured"]
            estimate = row["estimate"]
            if estimate is not None:
                priced += count if row["provider"] == "ollama" else measured
                known += estimate
            values = (f'{row["provider"].upper()} / {row["model"]}', count, row["failed"], row["cancelled"],
                      "—" if row["avg_ms"] is None else f'{row["avg_ms"]/1000:.2f} s',
                      f'{row["incoming"]:,}' if measured else "—", f'{row["outgoing"]:,}' if measured else "—",
                      f"{measured}/{count}", f"${estimate:.6f}" if estimate is not None else "—")
            for col, value in enumerate(values):
                self.table.setItem(index, col, QTableWidgetItem(str(value)))
            if (row["provider"], row["model"]) == key:
                next_selection = index
        self.table.resizeColumnsToContents()
        if self.rows:
            self.table.selectRow(next_selection)
            total = sum(row["attempts"] for row in self.rows)
            price = f"${known:.6f} across {priced}/{total} attempts" if priced else "unavailable"
            self.note.setText(f"{total} chat provider attempts. Estimated API cost: {price}.")
        else:
            self.note.setText("No chat requests recorded in this period. Send a chat request, then refresh."
                              if self.store else "Usage storage is unavailable.")
        self.selection_changed()

    def edit_rates(self):
        index = self.table.currentRow()
        if not 0 <= index < len(self.rows):
            return
        row = self.rows[index]
        if row["provider"] == "ollama":
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Model rates")
        form = QFormLayout(dialog)
        model = QLabel(f'{row["provider"].upper()} / {row["model"]}')
        model.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(model)
        controls = []
        for label, key in (("Input USD per million tokens", "input_rate"), ("Output USD per million tokens", "output_rate")):
            spin = QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(0, 1_000_000)
            spin.setValue(row[key] or 0)
            form.addRow(label, spin)
            controls.append(spin)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.store.set_rates(row["provider"], row["model"], *(spin.value() for spin in controls))
            except (sqlite3.Error, ValueError):
                QMessageBox.warning(self, "Model rates", "Rates could not be saved. Please try again.")
                return
            self.refresh()
