// Roda Liso - AMD FidelityFX Super Resolution 1.0 (licença MIT, ver terceiros/fsr/license.txt).
// Os algoritmos são os arquivos originais da AMD; aqui só ficam as funções de leitura que eles pedem.
#include "parametros.hlsli"

Texture2D<float4> tImagem : register(t0);
SamplerState sLinear : register(s0);

#define A_GPU 1
#define A_HLSL 1
#include "terceiros/fsr/ffx_a.h"

#define FSR_EASU_F 1
AF4 FsrEasuRF(AF2 p) { return tImagem.GatherRed(sLinear, p, int2(0, 0)); }
AF4 FsrEasuGF(AF2 p) { return tImagem.GatherGreen(sLinear, p, int2(0, 0)); }
AF4 FsrEasuBF(AF2 p) { return tImagem.GatherBlue(sLinear, p, int2(0, 0)); }

#define FSR_RCAS_F 1
AF4 FsrRcasLoadF(ASU2 p) { return tImagem.Load(int3(clamp(p, int2(0, 0), int2(gTamDestino) - 1), 0)); }
void FsrRcasInputF(inout AF1 r, inout AF1 g, inout AF1 b) {}

#include "terceiros/fsr/ffx_fsr1.h"

// Ampliação que acompanha as bordas: gTam = imagem de origem, gTamDestino = tamanho ampliado
float4 PS_Easu(float4 pos : SV_Position) : SV_Target
{
    AU4 c0, c1, c2, c3;
    FsrEasuCon(c0, c1, c2, c3, gTam.x, gTam.y, gTam.x, gTam.y, gTamDestino.x, gTamDestino.y);
    AF3 c;
    FsrEasuF(c, AU2(pos.xy - gOrigem), c0, c1, c2, c3);
    return float4(c, 1);
}

// Nitidez do FSR: a intensidade da AMD é em "paradas" (0 = máxima; cada 1 a mais corta pela metade)
float4 PS_Rcas(float4 pos : SV_Position) : SV_Target
{
    AU4 con;
    FsrRcasCon(con, max(0.0, (0.85 - gNitidez) * 2.0 + 0.2));
    AF1 r, g, b;
    FsrRcasF(r, g, b, AU2(pos.xy - gOrigem), con);
    return float4(r, g, b, 1);
}
