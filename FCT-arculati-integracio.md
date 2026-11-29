# FCT – Arculati integráció és színpaletta

## 4. VS Code – fejlesztőagent utasítása

Integráld a projektbe az `assets` könyvtárban található, jóváhagyott FCT arculati elemeket.

### Kötelező követelmények

1. Az `FCT.ico` legyen a program futtatható EXE-fájljának hivatalos ikonja.
2. Használd az ikont a Windows címsorában, a tálcán, az asztali parancsikonon és a telepítőben.
3. A hivatalos FCT-logó jelenjen meg az indítóképernyőn, a főablak megfelelő részén és a Névjegy ablakban.
4. A logót használd a HTML- és PDF-riportok fejlécében is.
5. A grafikus elemek méretarányát őrizd meg.
6. Az eredeti grafikai fájlokat ne módosítsd.
7. A grafikus erőforrásokat a programba ágyazva kezeld, internetkapcsolat nélkül.
8. A sötét témában biztosítsd a logó megfelelő olvashatóságát.
9. Minden integrációs kódot láss el részletes magyar nyelvű kommentekkel.
10. Ellenőrizd a megjelenítést különböző Windows DPI-beállítások mellett.
11. Dokumentáld az integrációt és a tesztelés eredményeit.
12. Az aktuális fejlesztési mérföldkő határait ne lépd túl. Ha a grafikus felület még nem készült el, az arculati integrációt rögzítsd későbbi feladatként.

**Az integráció során továbbra is a `plan.md` fejlesztési specifikáció követelményei az irányadók.**

## 5. Javasolt arculati színpaletta

A jóváhagyott grafikákhoz igazodó színvilág a teljes grafikus felülethez:

| Szín | HEX-kód | Felhasználás |
|---|---|---|
| Mély tengerészkék | `#031426` | Fő háttér |
| Sötétkék | `#082B4D` | Panelek |
| Technológiai kék | `#0078D4` | Aktív vezérlők |
| Ciánkék | `#00D9FF` | Kiemelések |
| Jégkék | `#B8E8FF` | Másodlagos elemek |
| Fehér | `#F2F7FC` | Szövegek |
| Zöld | `#22C55E` | Ellenőrzött üzenetek |
| Sárga | `#F59E0B` | Ellenőrizendő üzenetek |
| Piros | `#EF4444` | Hibák |

A grafikai csomag raszteres grafikákat tartalmaz, SVG-vektoros változatot nem. A tényleges WPF-integrációt és a Windows alatti megjelenítést a fejlesztés során kell ellenőrizni.
