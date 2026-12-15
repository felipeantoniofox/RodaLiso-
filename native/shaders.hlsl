// Roda Liso - Gerador de Quadros: shaders (código próprio do projeto).
//
// Visão geral do algoritmo (interpolação com estimativa bilateral de movimento):
//   1. CS_Luma   : reduz cada quadro capturado a uma pirâmide de brilho (1/2, 1/4, 1/8, 1/16, 1/32).
//   2. CS_Fluxo  : do nível mais grosso ao mais fino, procura para cada bloco DO QUADRO NOVO o vetor v que
//                  faz anterior(p - v*t) ficar igual a atual(p + v*(1-t)). Como a busca parte do quadro que
//                  vai ser desenhado, a imagem gerada não tem "buracos".
//   3. CS_Filtro : mediana vetorial 3x3 (tira vetores isolados errados) e média dos vizinhos parecidos com ela.
//   4. CS_Propaga: cada bloco experimenta o vetor dos vizinhos e fica com o melhor; depois passa de novo pelo
//                  filtro. Sem isso, desenhos repetidos (zebra de pista, grades) confundem um bloco com o seguinte.
//   5. PS_Movimento : desloca os dois quadros pelo vetor e mistura, com proteção para HUD parado, bordas da
//                  tela, regiões encobertas e cortes de cena.
// Vetores em pixels da tela, do quadro anterior para o atual.

#include "parametros.hlsli"

SamplerState sLinear : register(s0); // bilinear, clamp

static const float CELULA = 4.0;     // cada vetor cobre 4x4 pixels do nível (a janela comparada é 8x8)

// ------------------------------------------------------------------ 1. pirâmide de brilho
Texture2D<float4> tEntrada : register(t0);
RWTexture2D<float> uLuma : register(u0);

[numthreads(8, 8, 1)]
void CS_LumaCor(uint3 id : SV_DispatchThreadID)
{
    float3 c = tEntrada.SampleLevel(sLinear, (id.xy + 0.5) / gTamDestino, 0).rgb;
    uLuma[id.xy] = dot(c, float3(0.299, 0.587, 0.114));
}

[numthreads(8, 8, 1)]
void CS_LumaReduz(uint3 id : SV_DispatchThreadID)
{
    uLuma[id.xy] = tEntrada.SampleLevel(sLinear, (id.xy + 0.5) / gTamDestino, 0).r;
}

// ------------------------------------------------------------------ 2. estimativa de movimento
Texture2D<float>  tLumaAnt : register(t0);
Texture2D<float>  tLumaAtu : register(t1);
Texture2D<float4> tPai     : register(t2);
RWTexture2D<float4> uFluxo : register(u0);

// Diferença média entre as duas janelas 8x8. 16 amostras bilineares: cada uma já é a média de 2x2 pixels.
float Diferenca(float2 centro, float2 v)
{
    float2 pa = centro - v * gT;
    float2 pb = centro + v * (1.0 - gT);
    float soma = 0;
    [unroll] for (int y = 0; y < 4; y++)
        [unroll] for (int x = 0; x < 4; x++)
        {
            float2 d = (float2(x, y) * 2.0 - 3.0) * gEscala;
            soma += abs(tLumaAnt.SampleLevel(sLinear, (pa + d) / gTam, 0)
                      - tLumaAtu.SampleLevel(sLinear, (pb + d) / gTam, 0));
        }
    return soma / 16.0;
}

[numthreads(8, 8, 1)]
void CS_Fluxo(uint3 id : SV_DispatchThreadID)
{
    float2 centro = (id.xy + 0.5) * CELULA * gEscala;
    float2 melhor = 0;
    float semMovimento = Diferenca(centro, 0);
    float custo = semMovimento - 0.002; // leve preferência por "parado" (áreas lisas, HUD)
    float2 referencia = 0;
    // quanto custa se afastar do vetor de referência: evita vetores aleatórios em áreas sem textura
    float lambda = 0.0015 / gEscala;

    if (!gPrimeiro)
    {
        uint lp, ap;
        tPai.GetDimensions(lp, ap);
        float2 uvPai = centro / (gEscala * 2.0 * CELULA) / float2(lp, ap);
        referencia = tPai.SampleLevel(sLinear, uvPai, 0).xy;
        int2 base = int2(floor(uvPai * float2(lp, ap) - 0.5));
        float c = Diferenca(centro, referencia);
        if (c < custo) { custo = c; melhor = referencia; }
        [loop] for (int j = -1; j <= 2; j++)
            [loop] for (int i = -1; i <= 2; i++)
            {
                float2 v = tPai.Load(int3(clamp(base + int2(i, j), 0, int2(lp, ap) - 1), 0)).xy;
                float cc = Diferenca(centro, v) + lambda * length(v - referencia);
                if (cc < custo) { custo = cc; melhor = v; }
            }
    }

    // Busca completa em volta de "parado". Nos níveis médios ela encontra objetos pequenos que andam em
    // direção diferente do fundo (eles somem nos níveis grossos e o vetor do pai não serve para eles).
    [loop] for (int y = -gRaio; y <= gRaio; y++)
        [loop] for (int x = -gRaio; x <= gRaio; x++)
        {
            float2 v = float2(x, y) * gEscala;
            float c = Diferenca(centro, v) + lambda * length(v - referencia);
            if (c < custo) { custo = c; melhor = v; }
        }

    // refino em cruz com passo decrescente
    static const float2 CRUZ[4] = { float2(1, 0), float2(-1, 0), float2(0, 1), float2(0, -1) };
    float passo = gEscala;
    int etapas = gFino ? 4 : 2;
    [loop] for (int e = 0; e < etapas; e++)
    {
        float2 origem = melhor;
        [loop] for (int k = 0; k < 4; k++)
        {
            float2 v = origem + CRUZ[k] * passo;
            float c = Diferenca(centro, v) + lambda * length(v - referencia);
            if (c < custo) { custo = c; melhor = v; }
        }
        if (e > 0) passo *= 0.5;
    }
    uFluxo[id.xy] = float4(melhor, Diferenca(centro, melhor), semMovimento);
}

// ------------------------------------------------------------------ 2b. propagação entre vizinhos
// tPai = vetores já filtrados deste mesmo nível
[numthreads(8, 8, 1)]
void CS_Propaga(uint3 id : SV_DispatchThreadID)
{
    static const int2 VIZINHOS[12] = { int2(1, 0), int2(-1, 0), int2(0, 1), int2(0, -1), int2(3, 0), int2(-3, 0),
                                       int2(0, 3), int2(0, -3), int2(7, 0), int2(-7, 0), int2(0, 7), int2(0, -7) };
    float2 centro = (id.xy + 0.5) * CELULA * gEscala;
    int2 tam = int2(gTamDestino);
    float4 atual = tPai.Load(int3(id.xy, 0));
    float2 melhor = atual.xy;
    float custo = Diferenca(centro, melhor);
    [loop] for (int k = 0; k < 12; k++)
    {
        float2 v = tPai.Load(int3(clamp(int2(id.xy) + VIZINHOS[k], 0, tam - 1), 0)).xy;
        float c = Diferenca(centro, v);
        if (c + 0.002 < custo) { custo = c; melhor = v; } // só troca se for claramente melhor
    }
    static const float2 CRUZ_FINA[4] = { float2(1, 0), float2(-1, 0), float2(0, 1), float2(0, -1) };
    float passo = gEscala * 0.5;
    [loop] for (int e = 0; e < 2; e++)
    {
        float2 origem = melhor;
        [loop] for (int k = 0; k < 4; k++)
        {
            float2 v = origem + CRUZ_FINA[k] * passo;
            float c = Diferenca(centro, v);
            if (c < custo) { custo = c; melhor = v; }
        }
        passo *= 0.5;
    }
    uFluxo[id.xy] = float4(melhor, custo, atual.w);
}

// ------------------------------------------------------------------ 3. mediana vetorial
Texture2D<float4> tFluxoBruto : register(t0);

[numthreads(8, 8, 1)]
void CS_Filtro(uint3 id : SV_DispatchThreadID)
{
    int2 tam = int2(gTamDestino);
    float4 viz[9];
    int n = 0;
    [unroll] for (int y = -1; y <= 1; y++)
        [unroll] for (int x = -1; x <= 1; x++)
            viz[n++] = tFluxoBruto.Load(int3(clamp(int2(id.xy) + int2(x, y), 0, tam - 1), 0));
    float menor = 1e9;
    float2 escolhido = viz[4].xy;
    [unroll] for (int i = 0; i < 9; i++)
    {
        float soma = 0;
        [unroll] for (int j = 0; j < 9; j++)
            soma += length(viz[i].xy - viz[j].xy);
        soma += (i == 4) ? 0.0 : 0.5;
        if (soma < menor) { menor = soma; escolhido = viz[i].xy; }
    }
    // média com os vizinhos que concordam com a mediana: campo liso onde a superfície é uma só (pista em
    // perspectiva), sem misturar objetos que andam diferente. Quem combinou melhor (z baixo) pesa mais.
    float2 acumulado = 0;
    float peso = 0;
    [unroll] for (int k = 0; k < 9; k++)
    {
        float w = exp(-length(viz[k].xy - escolhido) / 8.0) / (0.02 + viz[k].z);
        acumulado += viz[k].xy * w;
        peso += w;
    }
    uFluxo[id.xy] = float4(acumulado / peso, viz[4].zw);
}

// ------------------------------------------------------------------ 4. desenho na tela
void VS_Tela(uint id : SV_VertexID, out float4 pos : SV_Position)
{
    float2 uv = float2((id << 1) & 2, id & 2);
    pos = float4(uv * float2(2, -2) + float2(-1, 1), 0, 1);
}

Texture2D<float4> tAnt   : register(t0);
Texture2D<float4> tAtu   : register(t1);
Texture2D<float4> tFluxo : register(t2);
Texture2D<float>  tLumaA : register(t3);
Texture2D<float>  tLumaB : register(t4);

// Quadro real, sem alteração
float4 PS_Copia(float4 pos : SV_Position) : SV_Target
{
    return float4(tAnt.Load(int3(pos.xy, 0)).rgb, 1);
}

// Modo simples: média ponderada dos dois quadros (sem movimento)
float4 PS_Mistura(float4 pos : SV_Position) : SV_Target
{
    int3 p = int3(pos.xy, 0);
    return float4(lerp(tAnt.Load(p).rgb, tAtu.Load(p).rgb, gT), 1);
}

struct Amostra { float3 a; float3 b; float erro; };

Amostra Avaliar(float2 p, float2 v)
{
    Amostra r;
    float2 ua = (p - v * gT) / gTam;
    float2 ub = (p + v * (1.0 - gT)) / gTam;
    r.a = tAnt.SampleLevel(sLinear, ua, 0).rgb;
    r.b = tAtu.SampleLevel(sLinear, ub, 0).rgb;
    float3 d = abs(r.a - r.b);
    // cor do pixel + brilho da vizinhança (a vizinhança evita coincidências de um pixel só)
    r.erro = 0.5 * max(d.r, max(d.g, d.b))
           + 0.5 * abs(tLumaA.SampleLevel(sLinear, ua, 0) - tLumaB.SampleLevel(sLinear, ub, 0));
    return r;
}

float4 PS_Movimento(float4 pos : SV_Position) : SV_Target
{
    float2 p = pos.xy;
    int3 ip = int3(pos.xy, 0);
    uint lf, af, niveis;
    tFluxo.GetDimensions(0, lf, af, niveis);

    // corte de cena: o último mipmap do fluxo tem a média do quadro inteiro (z = erro com movimento, w = sem).
    // Se nem o melhor movimento explica a diferença, as imagens não são da mesma cena.
    float2 erroMedio = tFluxo.Load(int3(0, 0, niveis - 1)).zw;
#ifdef DEPURAR
    return float4(erroMedio * 2, 0, 1);
#endif
    float3 proximo = gT < 0.5 ? tAnt.Load(ip).rgb : tAtu.Load(ip).rgb;
    if (erroMedio.x > gCorte && erroMedio.x > 0.22 * erroMedio.y)
        return float4(proximo, 1);

    // região parada (HUD, menus, legendas): usa os pixels originais, sem deslocar nada
    float parado = 0;
    [unroll] for (int y = -1; y <= 1; y++)
        [unroll] for (int x = -1; x <= 1; x++)
        {
            float2 uv = (p + float2(x, y) * 2.0) / gTam;
            parado = max(parado, abs(tLumaA.SampleLevel(sLinear, uv, 0) - tLumaB.SampleLevel(sLinear, uv, 0)));
        }
    if (parado < 0.006)
        return float4(lerp(tAnt.Load(ip).rgb, tAtu.Load(ip).rgb, gT), 1);

    float2 g = p / (CELULA * gEscala); // posição na grade de vetores
    float2 vBase = tFluxo.SampleLevel(sLinear, g / float2(lf, af), 0).xy;
    Amostra m = Avaliar(p, vBase);
    float2 vMelhor = vBase;
    int2 base = int2(floor(g - 0.5));
    [unroll] for (int j = 0; j < 2; j++)
        [unroll] for (int i = 0; i < 2; i++)
        {
            float2 v = tFluxo.Load(int3(clamp(base + int2(i, j), 0, int2(lf, af) - 1), 0)).xy;
            Amostra c = Avaliar(p, v);
            c.erro += 0.006;
            if (c.erro < m.erro) { m = c; vMelhor = v; }
        }
    // Pixel idêntico nos dois quadros é quase sempre HUD: "parado" vence com pouca vantagem. Onde o pixel mudou,
    // precisa ser muito melhor; com margem pequena ele fazia pontinhos soltos na pista.
    float3 mudanca = abs(tAnt.Load(ip).rgb - tAtu.Load(ip).rgb);
    Amostra z = Avaliar(p, 0);
    z.erro += lerp(0.015, 0.12, smoothstep(0.008, 0.04, max(mudanca.r, max(mudanca.g, mudanca.b))));
    if (z.erro < m.erro) { m = z; vMelhor = 0; }

    // pixel que veio de fora da tela: só o outro quadro tem a informação
    float2 pa = p - vMelhor * gT;
    float2 pb = p + vMelhor * (1.0 - gT);
    bool aFora = any(pa < 0) || any(pa > gTam);
    bool bFora = any(pb < 0) || any(pb > gTam);
    if (aFora && !bFora) return float4(m.b, 1);
    if (bFora && !aFora) return float4(m.a, 1);

    // Mistura os dois lados. Trocar para um só quadro quando discordavam deixava as bordas serrilhadas.
    return float4(lerp(m.a, m.b, gT), 1);
}

// Nitidez adaptativa opcional: realça detalhe limitado ao mínimo/máximo da vizinhança (não cria halos)
float4 PS_Nitidez(float4 pos : SV_Position) : SV_Target
{
    int2 p = int2(pos.xy);
    int2 lim = int2(gTam) - 1;
    float3 c = tAnt.Load(int3(p, 0)).rgb;
    float3 n = tAnt.Load(int3(clamp(p + int2(0, -1), 0, lim), 0)).rgb;
    float3 s = tAnt.Load(int3(clamp(p + int2(0, 1), 0, lim), 0)).rgb;
    float3 l = tAnt.Load(int3(clamp(p + int2(1, 0), 0, lim), 0)).rgb;
    float3 o = tAnt.Load(int3(clamp(p + int2(-1, 0), 0, lim), 0)).rgb;
    float3 mn = min(c, min(min(n, s), min(l, o)));
    float3 mx = max(c, max(max(n, s), max(l, o)));
    float3 r = c + (c - (n + s + l + o) * 0.25) * gNitidez * 1.5;
    return float4(clamp(r, mn, mx), 1);
}

// Tela cheia: amplia a imagem (Catmull-Rom, mais definida que a bilinear) e aplica a nitidez já no tamanho final.
// gTam = tamanho da imagem de origem; gOrigem e gTamDestino = onde ela fica na tela.
float4 PS_Escala(float4 pos : SV_Position) : SV_Target
{
    float2 uv = (pos.xy - gOrigem) / gTamDestino;
    float2 p = uv * gTam - 0.5;
    float2 i = floor(p), f = p - i;
    float2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    float2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    float2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    float2 w3 = f * f * (-0.5 + 0.5 * f);
    float2 w12 = w1 + w2;
    float2 t0 = (i - 0.5) / gTam, t3 = (i + 2.5) / gTam, t12 = (i + 0.5 + w2 / w12) / gTam;
    float3 c = tAnt.SampleLevel(sLinear, float2(t12.x, t0.y), 0).rgb * (w12.x * w0.y)
             + tAnt.SampleLevel(sLinear, float2(t0.x, t12.y), 0).rgb * (w0.x * w12.y)
             + tAnt.SampleLevel(sLinear, float2(t12.x, t12.y), 0).rgb * (w12.x * w12.y)
             + tAnt.SampleLevel(sLinear, float2(t3.x, t12.y), 0).rgb * (w3.x * w12.y)
             + tAnt.SampleLevel(sLinear, float2(t12.x, t3.y), 0).rgb * (w12.x * w3.y);
    c /= w12.x * w0.y + w0.x * w12.y + w12.x * w12.y + w3.x * w12.y + w12.x * w3.y; // os 4 cantos ficam de fora
    if (gNitidez > 0.001)
    {
        float2 d = 1.0 / gTam;
        float3 m = tAnt.SampleLevel(sLinear, uv, 0).rgb;
        float3 n = tAnt.SampleLevel(sLinear, uv - float2(0, d.y), 0).rgb;
        float3 s = tAnt.SampleLevel(sLinear, uv + float2(0, d.y), 0).rgb;
        float3 o = tAnt.SampleLevel(sLinear, uv - float2(d.x, 0), 0).rgb;
        float3 l = tAnt.SampleLevel(sLinear, uv + float2(d.x, 0), 0).rgb;
        float3 mn = min(min(m, c), min(min(n, s), min(o, l)));
        float3 mx = max(max(m, c), max(max(n, s), max(o, l)));
        c = clamp(c + (m - (n + s + o + l) * 0.25) * gNitidez * 1.5, mn, mx);
    }
    return float4(saturate(c), 1);
}

// Cursor do mouse redesenhado na tela cheia (textura com alfa pré-multiplicado)
float4 PS_Cursor(float4 pos : SV_Position) : SV_Target
{
    return tAnt.SampleLevel(sLinear, (pos.xy - gOrigem) / gTamDestino, 0);
}

// Cópia de uma textura já no tamanho final para o retângulo dela na tela (saída do FSR/NIS)
float4 PS_Recorte(float4 pos : SV_Position) : SV_Target
{
    return float4(tAnt.Load(int3(pos.xy - gOrigem, 0)).rgb, 1);
}
