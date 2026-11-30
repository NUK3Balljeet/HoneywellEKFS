$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath($PSScriptRoot)+[IO.Path]::DirectorySeparatorChar
$rows=Import-Csv -LiteralPath (Join-Path $PSScriptRoot 'PACKAGE_MANIFEST.csv')
$count=0
foreach($row in $rows){
    $file=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot $row.RelativePath))
    if(!$file.StartsWith($root,[StringComparison]::OrdinalIgnoreCase)){throw 'Manifest path leaves the package'}
    $item=Get-Item -LiteralPath $file
    if($item.Length -ne [long]$row.Bytes -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -cne $row.SHA256){throw ('Checksum mismatch: '+$row.RelativePath)}
    $count++
}
Write-Output ('PASS SHA256 verification: '+$count+' packaged source/dependency/data files. Files generated after extraction are not part of the manifest.')
