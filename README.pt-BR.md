# Kysona M600 para Linux

Port nativo (Python + GTK4/libadwaita) do software Windows **"KYSOAN Gaming Mouse"** (v1.0.0.4) para o
**Kysona M600** e os outros modelos do mesmo pacote (Aztec, M511, M600 V2). Conversa com o receptor
2,4 GHz (ou com o mouse no cabo) via `hidraw`, com o mesmo protocolo da `HIDUsb.dll` do fabricante.
Não precisa de driver de kernel.

[Read in English](README.md)

| Botões | DPI / Sensor |
|---|---|
| ![Botões](docs/screenshots/buttons.png) | ![DPI e sensor](docs/screenshots/performance.png) |

> Projeto não oficial, sem vínculo com a Kysona/Compx. Testado com um Kysona M600 (`3554:f57c`, firmware
> v1.15, receptor v1.11) no Ubuntu com GNOME/Wayland. Use por sua conta e risco: o app grava na memória
> flash do mouse.

## Funcionalidades

Todas as funções do software Windows, exceto a atualização de firmware (o pacote Windows não traz imagens
de firmware, então não há o que gravar): remapear os 6 botões (cliques, DPI, scroll, mídia, combos de até 3
teclas, fire key, DPI lock, macros), debounce, 1–8 estágios de DPI de 50 a 32000 com cor, polling rate,
sensor (LOD, LP/HP, motion sync, angle snapping, ripple, peak performance), LED de DPI, editor de macros
com gravação e ciclos, perfis 1–4, long distance, pareamento, restaurar padrão, bateria e versões de
firmware, idiomas English/한국어/简体中文 e Português (Brasil), início com a sessão e exportar/importar configuração (JSON próprio,
não lê o arquivo criptografado do Windows). A calibração de superfície é apenas visual, como no original.

## Idiomas

O idioma da interface segue o locale do sistema na primeira execução (`pt_BR` abre em português, `ko` em
coreano, `zh` em chinês e o resto em inglês) e pode ser trocado em Configurações → Idioma; a escolha fica salva.

Os idiomas são arquivos XML em `kysona/resources/Language/` (`<número>-<nome>.xml`; o nome aparece no
seletor). Os textos do fabricante ficam nas seções `Control`, `Dialog`, `ComboBox`, `KeyFunction`… e os
textos que só existem neste port (nomes das abas, estado da conexão, mensagens de erro) ficam na seção `App`.
Chaves ausentes caem para o inglês, então os arquivos em coreano e chinês funcionam sem a seção `App`. Para
adicionar um idioma, copie o `0-English.xml`, traduza os textos (mantendo os atributos `value`/`type`) e rode
os testes.

## Requisitos

Python ≥ 3.10, PyGObject, GTK ≥ 4.10 e libadwaita ≥ 1.5 (já presentes no Ubuntu 24.04 com GNOME).
Em Debian/Ubuntu: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`.

## Instalar e executar

```bash
git clone https://github.com/gsllucas/kysona-m600-linux.git
cd kysona-m600-linux

./build.sh                 # gera dist/kysona-m600.pyz (um único executável)
./dist/kysona-m600.pyz     # roda sem instalar

./install.sh               # instala em ~/.local/bin, atalho no menu e serviço systemd de usuário
./install.sh --udev        # idem + regra udev (pede sudo)
```

Se aparecer "Permission denied" em `/dev/hidrawN`, instale a regra `packaging/70-kysona.rules`
(`./install.sh --udev`) e reconecte o receptor.

### Início automático (systemd)

O app roda como serviço systemd **de usuário** (`~/.config/systemd/user/kysona-m600.service`), ligado a
`graphical-session.target`: sobe em segundo plano (sem janela) no login e reinicia se falhar. Abra a janela pelo menu de aplicativos. Também dá para ligar/desligar em
Configurações → "Run On System Boot".

```bash
systemctl --user status kysona-m600
journalctl --user -u kysona-m600
kysona-m600 --disable-autostart
```

O mouse dorme rápido; enquanto isso o app mostra "Device Offline, Please move mouse" e recarrega sozinho
quando ele acorda.

## Testes

```bash
python3 -m unittest discover -s tests -v
```

Os testes de UI precisam de sessão gráfica e são ignorados sem ela.

## Licença

Código-fonte sob licença MIT ([LICENSE](LICENSE)). Os arquivos em `kysona/resources/` vêm do software
Windows do fabricante e pertencem aos seus donos; estão incluídos apenas por interoperabilidade.
