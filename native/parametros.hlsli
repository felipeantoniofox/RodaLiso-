// Constantes comuns a todos os shaders (mesma ordem do struct Parametros do C++)
cbuffer Parametros : register(b0)
{
    float2 gTam;        // tamanho da imagem em pixels
    float2 gTamDestino; // tamanho da textura que está sendo calculada
    float  gT;          // instante do quadro novo: 0 = anterior, 1 = atual
    float  gEscala;     // quantos pixels de tela vale 1 pixel do nível atual (2, 4, 8, 16, 32)
    int    gPrimeiro;   // 1 = nível mais grosso (não tem pai)
    int    gFino;       // 1 = último nível (refino de subpixel)
    float  gNitidez;    // 0 a 1
    float  gCorte;      // erro médio acima do qual se considera corte de cena
    int    gRaio;       // raio da busca completa em pixels do nível (0 = sem busca, só refino)
    float  gFolga;
    float2 gOrigem;     // canto da imagem dentro da saída (tela cheia)
    float2 gFolga2;
};
