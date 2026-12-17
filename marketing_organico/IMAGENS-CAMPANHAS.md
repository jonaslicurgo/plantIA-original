# Imagens para campanhas — fontes, licenças e geração (documento interno)

Uso interno da Central de Marketing. Não copiar nomes de fornecedores para textos públicos.

## 1. Banco de fotografias licenciadas (integração pronta: `banco_imagens.py`)

| Item | Situação verificada em 17/12/2026 |
|---|---|
| Fornecedor | Unsplash: API oficial e gratuita (`api.unsplash.com`). O app já usa fotos do Unsplash (ver `docs/IMAGENS-PAGINA-INICIAL.md`). |
| Licença | Unsplash License: uso comercial gratuito; crédito não obrigatório. É proibido vender a foto sem alteração e montar banco concorrente. Fotos **Unsplash+** são pagas e o módulo as **descarta**. |
| Limites | Demonstração: 50 requisições/hora. Produção (após aprovação pelo Unsplash): 5.000/hora. O arquivo da imagem (`images.unsplash.com`) não conta. |
| Regras da API | Registrar o download (`download_location`) ao escolher uma foto e creditar o fotógrafo e o Unsplash com links. O módulo faz as duas coisas e grava `LICENCAS-FOTOS.json`. |
| Cadastro | Conta gratuita em https://unsplash.com/join → https://unsplash.com/oauth/applications → "New Application" → aceitar os termos da API → copiar a **Access Key**. A Secret Key não é necessária. |
| Custo | Zero. Nenhum plano pago envolvido. |

### Como a chave entra (nunca no chat, nunca no repositório)
- **Opção A (recomendada):** nas configurações do ambiente da nuvem, em *Network secrets*, cadastrar para o host `api.unsplash.com` o cabeçalho `Authorization` com o valor `Client-ID <Access Key>`. Em seguida, definir `PLANET_MKT_FOTOS_PROXY=1`. O processo nunca recebe a chave.
- **Opção B:** criar a variável de ambiente `PLANET_MKT_FOTOS_CHAVE` com a Access Key.

### Comandos
```bash
python -m marketing_organico fotos status
python -m marketing_organico fotos buscar mulher fotografando planta --orientacao portrait --cor green
python -m marketing_organico fotos baixar <ID> <ID> --destino <pasta> --largura 2160
```
As buscas ficam em cache por 24 horas para poupar o limite. Cada download grava a foto e atualiza o manifesto de licenças da pasta.

## 2. Geração de imagens inéditas (estudo, nada contratado nem gasto)

| Opção | Custo | Licença / uso comercial | Situação |
|---|---|---|---|
| **Higgsfield** (assinatura já existente, plano Plus, 923 créditos em 17/12) | Gerações por MCP/API **sempre descontam créditos**. O "ilimitado" vale só no site e para certos modelos, conforme o plano. | Os planos pagos incluem uso comercial; conferir nos termos vigentes. | O conector desta sessão é somente leitura. Gerar exige o conector completo (https://higgsfield.ai/mcp?tab=claude) **e** a autorização expressa do proprietário para usar créditos. |
| **Canva IA** (conector já disponível) | Consome a cota mensal de IA do Canva (a cota gratuita renova todo mês). | Conferir os termos do Canva para conteúdo gerado por IA antes do uso comercial. | Exige autorização, porque consome cota. |
| **FLUX.1 [schnell] local** no ComfyUI do computador do proprietário | Zero (energia local) | Apache 2.0: uso comercial permitido | Exige uma GPU de cerca de 12–16 GB em FP8. A central já tem `preparar-comfyui-windows.ps1` e `diagnostico-windows.ps1`. Esta nuvem não tem GPU. |

Recomendação para campanhas originais e premium:
- fotos reais licenciadas para pessoas e natureza (autenticidade);
- composição e direção de arte próprias;
- geração por IA só para peças-chave, com orçamento aprovado (Higgsfield pelo site no ilimitado, se o plano cobrir) ou de graça com FLUX local quando houver GPU.

Regras que continuam valendo:
- nunca gerar telas ou funcionalidades falsas do app;
- nunca gerar pessoas reais identificáveis;
- registrar o modelo, o prompt e a semente de cada peça gerada.
