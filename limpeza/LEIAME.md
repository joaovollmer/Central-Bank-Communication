# Limpeza das atas do Copom (fase 2)

As regras e as referências da literatura estão em `PROTOCOLO_LIMPEZA.md`.

## Como rodar (dentro de `Código\limpeza`)

```
pip install -r requirements.txt
python limpar_atas.py --so 210 250           # teste com duas atas
python limpar_atas.py                        # todas as atas em inglês
```

Por padrão, o script lê `Código\dados\brutos\bcb\minutes_copom` (as atas em inglês) e grava em
`Código\dados\limpos\bcb\minutes_copom`. Para outras pastas, use `--entrada` e `--saida`.
Os dados brutos nunca são alterados.
