"""Indicadores técnicos sencillos (sin dependencias)."""


def ema(xs, n):
    if not xs:
        return []
    k, e, out = 2 / (n + 1), xs[0], []
    for x in xs:
        e = x * k + e * (1 - k)
        out.append(e)
    return out


def atr(velas, n=14):
    h = [v[2] for v in velas]; l = [v[3] for v in velas]; c = [v[4] for v in velas]
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    return ema(tr, n)


def rsi(cierres, n=14):
    if len(cierres) < n + 1:
        return [50.0] * len(cierres)
    out = [50.0] * n
    g = sum(max(cierres[i] - cierres[i - 1], 0) for i in range(1, n + 1)) / n
    p = sum(max(cierres[i - 1] - cierres[i], 0) for i in range(1, n + 1)) / n
    out.append(100 - 100 / (1 + g / p) if p else 100.0)
    for i in range(n + 1, len(cierres)):
        d = cierres[i] - cierres[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        p = (p * (n - 1) + max(-d, 0)) / n
        out.append(100 - 100 / (1 + g / p) if p else 100.0)
    return out


def mediana(xs):
    s = sorted(xs)
    m = len(s) // 2
    return (s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2) if s else 0.0


def a_horas(velas15):
    """Agrupa velas de 15 min en velas de 1 h."""
    out = {}
    for t, o, h, l, c, v in velas15:
        k = t - t % 3_600_000
        if k not in out:
            out[k] = [k, o, h, l, c, v]
        else:
            x = out[k]; x[2] = max(x[2], h); x[3] = min(x[3], l); x[4] = c; x[5] += v
    return [out[k] for k in sorted(out)]
