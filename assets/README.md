# FCT – arculati csomag

A jóváhagyott Forensic Chat Transcriber logó és alkalmazásikon raszteres változatai, átlátszó PNG háttérrel. Az ICO több felbontást tartalmaz (16–256 px).

## Beépítés VS Code / WPF

Másold az `assets` mappát a WPF alkalmazás projektkönyvtárába (a .csproj mellé). A meglévő .csproj fájlba illeszd a következő elemeket, a duplikált bejegyzéseket kerülve:

```xml
<PropertyGroup>
  <ApplicationIcon>assets\icons\FCT.ico</ApplicationIcon>
</PropertyGroup>
<ItemGroup>
  <Resource Include="assets\icons\FCT.ico" />
  <Resource Include="assets\logos\FCT-logo.png" />
</ItemGroup>
```

A MainWindow XAML meglévő Window elemén állítsd be az `Icon="assets/icons/FCT.ico"` attribútumot. A logó megjelenítése például:

```xml
<Image Source="assets/logos/FCT-logo.png" Stretch="Uniform" MaxWidth="600" />
```

Az Inno Setup szkriptben (az elérési utat a szkript helyéhez igazítva):

```ini
[Setup]
SetupIconFile=assets\icons\FCT.ico
```

## Ellenőrzés

- Build után ellenőrizd az EXE ikonját, az ablak címsorát, a tálcát és a telepítőt.
- A logó sötétkék felirata világos háttéren olvasható a legjobban; sötét témában használj világos logópanelt.
- A 16 és 24 pixeles ikon az eredeti grafika lekicsinyített változata, nem külön optimalizált piktogram.
- A csomag nem tartalmaz vektoros SVG forrást, és nem módosítja a meglévő alkalmazáskódot. A WPF és Inno Setup integrációt a tényleges projektben kell tesztelni.
