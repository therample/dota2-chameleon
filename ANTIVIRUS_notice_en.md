# Verify the Windows download

Chameleon 16.2.3 is an unsigned PyInstaller one-file application. It unpacks its runtime into a temporary directory on launch. Applying a mod writes to the Dota 2 installation.

Download both assets from the [project releases](https://github.com/therample/dota2-chameleon/releases). Open PowerShell in the download folder and run

```powershell
$file = 'Chameleon-16.2.3-win-x64.exe'
$expected = (Get-Content -LiteralPath "$file.sha256" -Raw).Split(' ')[0]
(Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -eq $expected
```

`True` means that the bytes match the checksum. Compare the digest with the release description too. A checksum alone cannot establish that software is safe. If the result is `False` or your protection software flags the file, leave protection enabled, avoid running it and report the version, digest and detection name. You can also [build from source](docs/BuildCommand.txt).
