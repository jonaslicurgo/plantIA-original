/* PLANET-IA — página de vendas V4: configuração única das edições.
   A página tem um só código; este arquivo diz o que muda entre as edições.
   Edite apenas os valores. Nada aqui altera o aplicativo em produção. */
window.PLANET_CONFIG = {

  /* Endereços.
     appUrl: o aplicativo em produção (destino de cadastro, login e assinatura).
     siteUrl: o futuro domínio próprio da página (ex.: "https://www.planet-ia.com.br").
       Enquanto for null, nada é gerado. Quando preenchido, a página passa a declarar
       o endereço canônico e as versões por idioma (?lang=xx) para os buscadores. */
  appUrl: "https://app-planet.meuqi.ia.br",
  siteUrl: null,
  // Contato oficial do proprietário (rodapé "Contato").
  contactEmail: "planetia.contato@gmail.com",

  /* Medição de publicidade com consentimento. Aviso na primeira visita, com "Recusar" e "Aceitar";
     a escolha pode ser mudada nas "Preferências de privacidade" (rodapé), e só depois do aceite o
     pixel é carregado. cookieDomain: domínio comum à página e ao aplicativo, para a escolha valer nos
     dois (o aplicativo usa o mesmo valor em PLANET_ADS_COOKIE_DOMAIN). Use exclusivamente estes ids. */
  adsPixel: { id: "DCJ72KBC77U59480G8R0", enabled: false, cookieDomain: "meuqi.ia.br",
              /* Pixel da Meta (id oficial único): ligado com autorização do proprietário em 21/12/2026. */
              meta: { id: "1466684915624965", enabled: true } },

  /* Mercados. O mercado vem do país do visitante (fuso horário do aparelho), não do idioma,
     e o visitante pode corrigir no seletor "Preços para" (ou com ?mercado=BR|INTL).
     BR   — reais; cartão de crédito e Pix (Pix pré-pago, sem a promoção).
     INTL — dólares americanos; só cartão de crédito. A tela de pagamento pode mostrar
            o valor equivalente na moeda local do comprador no checkout. */
  markets: {
    BR:   { currency: "BRL", payment: ["card", "pix"],
            prices: { free: 0, plus_m: 19.90, plus_a: 149.90, prem_intro: 29.90, prem_m: 39.90, prem_a: 199.90 } },
    INTL: { currency: "USD", payment: ["card"],
            prices: { free: 0, plus_m: 4.99, plus_a: 39.99, prem_intro: 7.99, prem_m: 9.99, prem_a: 79.99 } }
  },

  /* Edições comerciais.
     br   — ativa. Português do Brasil, vídeos narrados pela influenciadora oficial.
     intl — preparada, ainda inativa. Demais idiomas, vídeo sem narração com música
            instrumental. A edição só escolhe vídeo e fotos; os preços seguem o mercado. */
  editions: {
    br:   { active: true,  langs: ["pt-BR"], market: "BR", video: "br" },
    intl: { active: false, langs: ["en", "es", "fr", "de", "it", "ja", "ko", "zh-Hans", "hi", "id", "ar"],
            market: null, fallbackMarket: "BR", video: "intl" }
  },

  /* Vídeos. Nenhum arquivo é baixado antes do clique em "Assistir".
     src: arquivo MP4 (H.264) ou WebM; srcMobile: versão leve opcional; poster: imagem de capa;
     vertical: true para vídeos 9:16; captions: legendas WebVTT.
     byLang: vídeo narrado específico de um idioma, que tem prioridade sobre a edição
       (ex.: "es": { src: "videos/planet-ia-es.mp4", captions: "videos/planet-ia-es.vtt" }). */
  videos: {
    br:   { src: "videos/planet-ia-br-1080.mp4",      // PLANET-IA_Publicidade_01, 1080×1920, 32 s
            srcMobile: "videos/planet-ia-br-720.mp4", // celulares e conexões lentas, 720×1280
            poster: "videos/planet-ia-br-capa.webp",
            vertical: true, captions: "videos/planet-ia-br.vtt", captionsLang: "pt-BR", narrated: true },
    // Edição internacional: o mesmo filme, narrado em português, com legendas no idioma do visitante.
    intl: { src: "videos/planet-ia-br-1080.mp4", srcMobile: "videos/planet-ia-br-720.mp4",
            poster: "videos/planet-ia-br-capa.webp", vertical: true,
            captions: "videos/planet-ia-en.vtt", captionsLang: "en", narrated: true },
    byLang: Object.fromEntries(["en", "es", "fr", "de", "it", "ja", "ko", "zh-Hans", "hi", "id", "ar"].map(l => [l,
      { src: "videos/planet-ia-br-1080.mp4", srcMobile: "videos/planet-ia-br-720.mp4",
        poster: "videos/planet-ia-br-capa.webp", vertical: true,
        captions: "videos/planet-ia-" + l + ".vtt", captionsLang: l, narrated: true }]))
  },

  /* Fotografias com texto em português gravado na imagem.
     intl: versão da mesma cena sem texto, para a edição internacional (ainda não existe;
     enquanto for null, a fotografia original continua sendo usada). */
  scenes: {
    trilha: { src: "assets/cenas/cena-trilha", textoPt: true, intl: null },
    dupla:  { src: "assets/cenas/cena-dupla",  textoPt: true, intl: null }
  }
};
