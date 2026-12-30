"""Leitor mínimo de GRIB2 (grade regular, empacotamento 5.3), o formato da chuva MERGE do INPE."""
import struct


def _sinal(b):
    v = int.from_bytes(b, "big")
    topo = 1 << (8 * len(b) - 1)
    return -(v & (topo - 1)) if v & topo else v


def _inteiros(b, pos, n, bits):
    if not bits:
        return [0] * n
    ini, fim = pos >> 3, (pos + n * bits + 7) >> 3
    x = int.from_bytes(b[ini:fim], "big") >> ((fim << 3) - (pos + n * bits))
    mascara = (1 << bits) - 1
    out = [0] * n
    for i in range(n - 1, -1, -1):
        out[i] = x & mascara
        x >>= bits
    return out


class Grade:
    def __init__(self, nx, ny, lat0, lon0, passo, valores):
        self.nx, self.ny, self.lat0, self.lon0, self.passo, self.v = nx, ny, lat0, lon0, passo, valores

    def em(self, lat, lon):
        i = round((lon - self.lon0) / self.passo)
        j = round((lat - self.lat0) / self.passo)
        if not (0 <= i < self.nx and 0 <= j < self.ny):
            raise ValueError("ponto fora da grade")
        return self.v[j * self.nx + i]


def primeira_mensagem(b):
    if b[:4] != b"GRIB" or b[7] != 2:
        raise ValueError("não é GRIB2")
    q, s = 16, {}
    while b[q : q + 4] != b"7777":
        tam, num = struct.unpack(">IB", b[q : q + 5])
        if tam < 5:
            raise ValueError("GRIB2 corrompido")
        s[num] = b[q : q + tam]
        q += tam
    g, r = s[3], s[5]
    if g[12:14] != b"\0\0" or r[9:11] != b"\0\3" or s[6][5] != 255 or g[71] != 64 or r[22] != 0:
        raise ValueError("o INPE mudou o formato do arquivo de chuva")
    nx, ny = struct.unpack(">II", g[30:38])
    lat0, lon0 = _sinal(g[46:50]) / 1e6, _sinal(g[50:54]) / 1e6
    passo = struct.unpack(">I", g[63:67])[0] / 1e6
    n = struct.unpack(">I", r[5:9])[0]
    ref, e, d, nb = struct.unpack(">f", r[11:15])[0], _sinal(r[15:17]), _sinal(r[17:19]), r[19]
    ng, wref, wbits, lref, linc, lult, lbits, ordem, extra = struct.unpack(">IBBIBIBBB", r[31:49])
    x, p, ini = s[7][5:], 0, []
    for _ in range(ordem):
        ini.append(_sinal(x[p : p + extra]))
        p += extra
    minimo = _sinal(x[p : p + extra])
    p += extra
    listas = []
    for bits in (nb, wbits, lbits):
        listas.append(_inteiros(x, p * 8, ng, bits))
        p += (ng * bits + 7) // 8
    refs, larg, comp = listas
    v, pos = [], p * 8
    for i in range(ng):
        k = lult if i == ng - 1 else lref + comp[i] * linc
        w, base = larg[i] + wref, refs[i] + minimo
        v += [z + base for z in _inteiros(x, pos, k, w)]
        pos += k * w
    if len(v) != n or n != nx * ny:
        raise ValueError("GRIB2 com número de pontos errado")
    if ordem == 1:
        v[0] = ini[0]
        for i in range(1, n):
            v[i] += v[i - 1]
    elif ordem == 2:
        v[0], v[1] = ini
        for i in range(2, n):
            v[i] += 2 * v[i - 1] - v[i - 2]
    f = 2.0**e / 10**d
    base = ref / 10**d
    return Grade(nx, ny, lat0, lon0 - 360 if lon0 > 180 else lon0, passo, [base + z * f for z in v])
