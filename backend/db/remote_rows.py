"""Represent remote query results using the SQLite row and cursor interface."""


class RemoteRow:
    def __init__(self, columns, values):
        self._columns = columns
        self._values = values

    def keys(self):
        return list(self._columns)

    def __getitem__(self, key):
        if isinstance(key, str):
            for index, column in enumerate(self._columns):
                if column == key or (column.isascii() and key.isascii()
                                     and column.lower() == key.lower()):
                    return self._values[index]
            raise IndexError("No item with that key")
        value = self._values[key]
        return tuple(value) if isinstance(key, slice) else value

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)


class RemoteCursor:
    def __init__(self, result):
        self.lastrowid = result["lastrowid"]
        self.rowcount = result["rowcount"]
        self._rows = (RemoteRow(result["columns"], values) for values in result["rows"])

    def __iter__(self):
        return self._rows

    def fetchone(self):
        return next(self._rows, None)

    def fetchall(self):
        return list(self._rows)
