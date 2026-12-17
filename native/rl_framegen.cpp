// Roda Liso - Gerador de Quadros (rl_framegen.dll)
//
// Captura a janela do jogo pela API oficial do Windows (Windows.Graphics.Capture), calcula quadros
// intermediários na GPU (Direct3D 11) e mostra o resultado em uma janela transparente a cliques por cima
// do jogo. NÃO injeta código, NÃO lê memória e NÃO altera arquivos do jogo.
//
// Uma thread dedicada faz tudo (janela, captura, GPU, ritmo). A interface em Python só chama as funções
// rl_* exportadas no fim do arquivo, por ctypes.

#include <windows.h>
#include <d3d11_4.h>
#include <dxgi1_6.h>
#include <dcomp.h>
#include <dwmapi.h>
#include <avrt.h>
#include <shellapi.h>
#include <magnification.h>
#include <wrl/client.h>

#include <winrt/base.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Metadata.h>
#include <winrt/Windows.Graphics.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "CS_LumaCor.h"
#include "CS_LumaReduz.h"
#include "CS_Fluxo.h"
#include "CS_Propaga.h"
#include "CS_Filtro.h"
#include "VS_Tela.h"
#include "PS_Copia.h"
#include "PS_Mistura.h"
#include "PS_Movimento.h"
#include "PS_Nitidez.h"
#include "PS_Escala.h"
#include "PS_Cursor.h"
#include "PS_Recorte.h"
#include "PS_Easu.h"
#include "PS_Rcas.h"
#include "CS_Nis.h"
#include "CS_NisNitidez.h"
#pragma warning(push)
#pragma warning(disable : 4324) // o alinhamento de 256 bytes do NIS é o que o buffer da GPU exige
#include "terceiros/nis/NIS_Config.h"
#pragma warning(pop)

#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "dcomp.lib")
#pragma comment(lib, "dwmapi.lib")
#pragma comment(lib, "avrt.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "windowsapp.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "magnification.lib")

using Microsoft::WRL::ComPtr;
namespace wgc = winrt::Windows::Graphics::Capture;
namespace wgd = winrt::Windows::Graphics::DirectX;

#define RL_API extern "C" __declspec(dllexport)

// ------------------------------------------------------------------ contrato com o Python
enum Estado : int32_t { PARADO = 0, INICIANDO = 1, ATIVO = 2, AGUARDANDO = 3, ERRO = 4 };
enum Modo : int32_t { MISTURA = 0, DESEMPENHO = 1, QUALIDADE = 2 };
enum Filtro : int32_t { PADRAO = 0, FSR1 = 1, NIS = 2 };

struct RLConfig
{
    uint32_t tamanho;       // sizeof(RLConfig): protege contra DLL e Python de versões diferentes
    int32_t  multiplicador; // 1 (só exibe), 2, 3, 4 ou 0 = automático (preenche a taxa do monitor)
    int32_t  modo;          // Modo
    float    nitidez;       // 0 a 1
    int32_t  sempre_visivel;// 1 = não esconder quando o jogo perde o foco (usado nos testes)
    int32_t  tela_cheia;    // 1 = amplia a janela do jogo para o monitor inteiro, mantendo a proporção
    int32_t  contador;      // 1 = mostra o FPS no canto superior esquerdo
    int32_t  filtro;        // Filtro: como amplia a imagem e dá nitidez
};

struct RLStatus
{
    uint32_t tamanho;
    int32_t  estado;
    int32_t  hr;
    float    fps_base;
    float    fps_saida;
    float    ms_gpu;            // tempo de GPU para montar um quadro gerado
    float    atraso_ms;         // atraso somado pelo gerador (estimado)
    float    hz_monitor;
    int32_t  largura, altura;
    uint32_t recuperacoes;      // vezes em que a GPU foi reiniciada e o motor voltou sozinho
    uint32_t reservado;
    uint64_t capturados, gerados, reais, perdidos;
    int32_t  saida_largura, saida_altura; // tamanho da imagem mostrada (maior que o do jogo na tela cheia)
    wchar_t  gpu[128];
    wchar_t  mensagem[256];
};

// ------------------------------------------------------------------ erros
struct ErroHR { HRESULT hr; const wchar_t* onde; };
static void Checar(HRESULT hr, const wchar_t* onde) { if (FAILED(hr)) throw ErroHR{ hr, onde }; }
static bool GpuPerdida(HRESULT hr)
{
    return hr == DXGI_ERROR_DEVICE_REMOVED || hr == DXGI_ERROR_DEVICE_RESET || hr == DXGI_ERROR_DEVICE_HUNG
        || hr == DXGI_ERROR_DRIVER_INTERNAL_ERROR;
}

// ------------------------------------------------------------------ relógio
static double Agora() // segundos
{
    static const double freq = [] { LARGE_INTEGER f; QueryPerformanceFrequency(&f); return double(f.QuadPart); }();
    LARGE_INTEGER c; QueryPerformanceCounter(&c);
    return double(c.QuadPart) / freq;
}

// ------------------------------------------------------------------ interpolação na GPU
struct Parametros
{
    float tam[2]; float destino[2];
    float t; float escala; int primeiro; int fino;
    float nitidez; float corte; int raio; float folga;
    float origem[2]; float folga2[2];
};

struct Textura
{
    ComPtr<ID3D11Texture2D> tex;
    ComPtr<ID3D11ShaderResourceView> srv;
    ComPtr<ID3D11UnorderedAccessView> uav;
    ComPtr<ID3D11RenderTargetView> rtv;
    UINT l = 0, a = 0;
};

static const float NITIDEZ_EXTREMA = 0.95f; // nível "Extremo" da interface (1.0): o FSR afia em dois passes
static const int NIVEIS = 5; // 1/2, 1/4, 1/8, 1/16, 1/32
static const int PROPAGACOES = 2; // voltas de troca de vetores entre blocos vizinhos

struct Quadro
{
    Textura cor;
    Textura luma[NIVEIS];
    double instante = 0;
    uint64_t numero = 0;
    bool lumaPronta = false;
};

class Interpolador
{
public:
    ComPtr<ID3D11Device> dev;
    ComPtr<ID3D11DeviceContext> ctx;
    UINT l = 0, a = 0;
    int filtro = PADRAO;

    void Iniciar(ID3D11Device* d, ID3D11DeviceContext* c)
    {
        dev = d; ctx = c;
        auto cs = [&](const BYTE* b, size_t n, ComPtr<ID3D11ComputeShader>& s) { Checar(dev->CreateComputeShader(b, n, nullptr, &s), L"shader"); };
        auto ps = [&](const BYTE* b, size_t n, ComPtr<ID3D11PixelShader>& s) { Checar(dev->CreatePixelShader(b, n, nullptr, &s), L"shader"); };
        cs(g_CS_LumaCor, sizeof g_CS_LumaCor, csLumaCor);
        cs(g_CS_LumaReduz, sizeof g_CS_LumaReduz, csLumaReduz);
        cs(g_CS_Fluxo, sizeof g_CS_Fluxo, csFluxo);
        cs(g_CS_Propaga, sizeof g_CS_Propaga, csPropaga);
        cs(g_CS_Filtro, sizeof g_CS_Filtro, csFiltro);
        ps(g_PS_Copia, sizeof g_PS_Copia, psCopia);
        ps(g_PS_Mistura, sizeof g_PS_Mistura, psMistura);
        ps(g_PS_Movimento, sizeof g_PS_Movimento, psMovimento);
        ps(g_PS_Nitidez, sizeof g_PS_Nitidez, psNitidez);
        ps(g_PS_Escala, sizeof g_PS_Escala, psEscala);
        ps(g_PS_Cursor, sizeof g_PS_Cursor, psCursor);
        ps(g_PS_Recorte, sizeof g_PS_Recorte, psRecorte);
        ps(g_PS_Easu, sizeof g_PS_Easu, psEasu);
        ps(g_PS_Rcas, sizeof g_PS_Rcas, psRcas);
        cs(g_CS_Nis, sizeof g_CS_Nis, csNis);
        cs(g_CS_NisNitidez, sizeof g_CS_NisNitidez, csNisNitidez);
        coefEscala = Tabela(&coef_scale[0][0]);
        coefNitidez = Tabela(&coef_usm[0][0]);
        D3D11_BUFFER_DESC bn{ sizeof(NISConfig), D3D11_USAGE_DYNAMIC, D3D11_BIND_CONSTANT_BUFFER, D3D11_CPU_ACCESS_WRITE, 0, 0 };
        Checar(dev->CreateBuffer(&bn, nullptr, &cbNis), L"buffer");
        D3D11_BLEND_DESC md{};
        md.RenderTarget[0] = { TRUE, D3D11_BLEND_ONE, D3D11_BLEND_INV_SRC_ALPHA, D3D11_BLEND_OP_ADD,
                               D3D11_BLEND_ONE, D3D11_BLEND_INV_SRC_ALPHA, D3D11_BLEND_OP_ADD, D3D11_COLOR_WRITE_ENABLE_ALL };
        Checar(dev->CreateBlendState(&md, &mistura), L"mistura");
        Checar(dev->CreateVertexShader(g_VS_Tela, sizeof g_VS_Tela, nullptr, &vs), L"shader");

        D3D11_SAMPLER_DESC sd{};
        sd.Filter = D3D11_FILTER_MIN_MAG_LINEAR_MIP_POINT;
        sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        sd.MaxLOD = D3D11_FLOAT32_MAX;
        Checar(dev->CreateSamplerState(&sd, &sampler), L"sampler");
        D3D11_BUFFER_DESC bd{ sizeof(Parametros), D3D11_USAGE_DYNAMIC, D3D11_BIND_CONSTANT_BUFFER, D3D11_CPU_ACCESS_WRITE, 0, 0 };
        Checar(dev->CreateBuffer(&bd, nullptr, &cb), L"buffer");
        D3D11_RASTERIZER_DESC rd{}; rd.FillMode = D3D11_FILL_SOLID; rd.CullMode = D3D11_CULL_NONE; rd.DepthClipEnable = TRUE;
        Checar(dev->CreateRasterizerState(&rd, &raster), L"raster");
    }

    void Redimensionar(UINT largura, UINT altura)
    {
        l = largura; a = altura;
        meio = Textura{};
        for (int n = 0; n < NIVEIS; n++)
        {
            UINT ln = Dim(l, n), an = Dim(a, n);
            UINT gl = (ln + 3) / 4, ga = (an + 3) / 4;
            fluxo[n] = Criar(gl, ga, DXGI_FORMAT_R16G16B16A16_FLOAT, true, false, 1);
            filtrado[n] = Criar(gl, ga, DXGI_FORMAT_R16G16B16A16_FLOAT, true, true, 0);
        }
        intermediaria = Criar(l, a, DXGI_FORMAT_B8G8R8A8_UNORM, false, true, 1);
        composta = Criar(l, a, DXGI_FORMAT_B8G8R8A8_UNORM, false, true, 1);
    }

    ID3D11RenderTargetView* Composta() const { return composta.rtv.Get(); }

    // Amplia o quadro montado em Composta() para o retângulo r da saída
    void Ampliar(ID3D11RenderTargetView* destino, const RECT& r, float nitidez)
    {
        const UINT dl = UINT(r.right - r.left), da = UINT(r.bottom - r.top);
        const bool igual = dl == l && da == a; // só centralizada (tela cheia sem ampliar)
        int f = filtro;
        NISConfig nis{};
        if (!igual && (dl < l || da < a)) f = PADRAO; // FSR e NIS são feitos para ampliar, não para reduzir
        if (!igual && f == NIS && !NVScalerUpdateConfig(nis, nitidez, 0, 0, l, a, l, a, 0, 0, dl, da, dl, da))
            f = PADRAO; // o NIS amplia até 2x
        if (f == PADRAO)
        {
            Parametros p = NoRetangulo(r);
            p.nitidez = nitidez;
            Enviar(p);
            ID3D11ShaderResourceView* srv[] = { composta.srv.Get() };
            Passe(psEscala.Get(), srv, 1, destino, &r);
        }
        else if (igual)
        {
            if (nitidez <= 0.001f) Recortar(composta, r, destino);
            else Afiar(composta, destino, r, nitidez);
        }
        else if (f == FSR1)
        {
            PrepararMeio(dl, da);
            Parametros p = Base(0);
            p.destino[0] = float(dl); p.destino[1] = float(da);
            Enviar(p);
            ID3D11ShaderResourceView* srv[] = { composta.srv.Get() };
            const RECT todo{ 0, 0, LONG(dl), LONG(da) };
            Passe(psEasu.Get(), srv, 1, meio.rtv.Get(), &todo);
            if (nitidez <= 0.001f) Recortar(meio, r, destino);
            else Afiar(meio, destino, r, nitidez);
        }
        else
        {
            PrepararMeio(dl, da);
            CalcularNis(csNis.Get(), composta, nis, dl, da, 32, 24);
            Recortar(meio, r, destino);
        }
    }

    void DesenharCursor(ID3D11ShaderResourceView* cursor, ID3D11RenderTargetView* destino, const RECT& r)
    {
        Enviar(NoRetangulo(r));
        ctx->OMSetBlendState(mistura.Get(), nullptr, 0xffffffff);
        Passe(psCursor.Get(), &cursor, 1, destino, &r);
        ctx->OMSetBlendState(nullptr, nullptr, 0xffffffff);
    }

    Quadro CriarQuadro()
    {
        Quadro q;
        q.cor = Criar(l, a, DXGI_FORMAT_B8G8R8A8_UNORM, false, false, 1);
        for (int n = 0; n < NIVEIS; n++)
            q.luma[n] = Criar(Dim(l, n), Dim(a, n), DXGI_FORMAT_R16_FLOAT, true, false, 1);
        return q;
    }

    // Desenha em `destino`: o quadro `q` sem alteração
    void DesenharReal(Quadro& q, ID3D11RenderTargetView* destino, float nitidez)
    {
        Parametros p = Base(0);
        ID3D11ShaderResourceView* srv[] = { q.cor.srv.Get() };
        Finalizar(psCopia.Get(), srv, 1, p, destino, nitidez);
    }

    // Desenha em `destino`: o quadro no instante t (0 a 1) entre `ant` e `atu`
    void DesenharGerado(Quadro& ant, Quadro& atu, float t, int modo, ID3D11RenderTargetView* destino, float nitidez)
    {
        Parametros p = Base(t);
        if (modo == MISTURA)
        {
            ID3D11ShaderResourceView* srv[] = { ant.cor.srv.Get(), atu.cor.srv.Get() };
            Finalizar(psMistura.Get(), srv, 2, p, destino, nitidez);
            return;
        }
        PrepararLuma(ant);
        PrepararLuma(atu);
        const int ultimo = modo == QUALIDADE ? 0 : 1; // vetores a cada 8 ou 16 pixels de tela
        for (int n = NIVEIS - 1; n >= ultimo; n--)
        {
            p.escala = float(2 << n);
            p.primeiro = n == NIVEIS - 1;
            p.fino = n == ultimo;
            p.raio = n >= 2 ? 6 : 0; // 1/32: +-192 px, 1/16: +-96 px, 1/8: +-48 px
            p.destino[0] = float(fluxo[n].l); p.destino[1] = float(fluxo[n].a);
            ID3D11ShaderResourceView* srv[] = { ant.luma[n].srv.Get(), atu.luma[n].srv.Get(),
                                                p.primeiro ? nullptr : filtrado[n + 1].srv.Get() };
            Calcular(csFluxo.Get(), srv, 3, fluxo[n], p);
            ID3D11ShaderResourceView* sf[] = { fluxo[n].srv.Get() };
            Calcular(csFiltro.Get(), sf, 1, filtrado[n], p);
            // a camada mais fina (só no modo Qualidade) tem 4x mais blocos: lá a troca custa caro e rende pouco
            for (int volta = 0; n > 0 && volta < PROPAGACOES; volta++)
            {
                ID3D11ShaderResourceView* sp[] = { ant.luma[n].srv.Get(), atu.luma[n].srv.Get(), filtrado[n].srv.Get() };
                Calcular(csPropaga.Get(), sp, 3, fluxo[n], p);
                Calcular(csFiltro.Get(), sf, 1, filtrado[n], p);
            }
        }
        ctx->GenerateMips(filtrado[ultimo].srv.Get()); // o último mipmap é o erro médio do quadro
        ID3D11ShaderResourceView* srv[] = { ant.cor.srv.Get(), atu.cor.srv.Get(), filtrado[ultimo].srv.Get(),
                                            ant.luma[0].srv.Get(), atu.luma[0].srv.Get() };
        Finalizar(psMovimento.Get(), srv, 5, p, destino, nitidez);
    }

private:
    Textura fluxo[NIVEIS], filtrado[NIVEIS], intermediaria, composta;
    ComPtr<ID3D11PixelShader> psEscala, psCursor, psRecorte, psEasu, psRcas;
    Textura meio; // resultado da ampliação/nitidez do FSR e do NIS, no tamanho final
    Textura extra; // passe intermediário do FSR no nível Extremo
    ComPtr<ID3D11ComputeShader> csNis, csNisNitidez;
    ComPtr<ID3D11ShaderResourceView> coefEscala, coefNitidez;
    ComPtr<ID3D11Buffer> cbNis;
    ComPtr<ID3D11BlendState> mistura;
    ComPtr<ID3D11ComputeShader> csLumaCor, csLumaReduz, csFluxo, csFiltro, csPropaga;
    ComPtr<ID3D11PixelShader> psCopia, psMistura, psMovimento, psNitidez;
    ComPtr<ID3D11VertexShader> vs;
    ComPtr<ID3D11SamplerState> sampler;
    ComPtr<ID3D11Buffer> cb;
    ComPtr<ID3D11RasterizerState> raster;

    static UINT Dim(UINT v, int n) { UINT d = 2u << n; return std::max(1u, (v + d - 1) / d); }

    Parametros Base(float t) const
    {
        Parametros p{};
        p.tam[0] = float(l); p.tam[1] = float(a);
        p.destino[0] = float(l); p.destino[1] = float(a);
        p.t = t; p.escala = 2; p.corte = 0.025f;
        return p;
    }

    Parametros NoRetangulo(const RECT& r) const
    {
        Parametros p = Base(0);
        p.origem[0] = float(r.left); p.origem[1] = float(r.top);
        p.destino[0] = float(r.right - r.left); p.destino[1] = float(r.bottom - r.top);
        return p;
    }

    Textura Criar(UINT tl, UINT ta, DXGI_FORMAT f, bool uav, bool rt, UINT mips)
    {
        Textura t; t.l = tl; t.a = ta;
        D3D11_TEXTURE2D_DESC d{};
        d.Width = tl; d.Height = ta; d.MipLevels = mips; d.ArraySize = 1; d.Format = f; d.SampleDesc.Count = 1;
        d.BindFlags = D3D11_BIND_SHADER_RESOURCE | (uav ? D3D11_BIND_UNORDERED_ACCESS : 0) | (rt ? D3D11_BIND_RENDER_TARGET : 0);
        if (mips == 0) d.MiscFlags = D3D11_RESOURCE_MISC_GENERATE_MIPS;
        Checar(dev->CreateTexture2D(&d, nullptr, &t.tex), L"textura");
        Checar(dev->CreateShaderResourceView(t.tex.Get(), nullptr, &t.srv), L"textura");
        if (uav) Checar(dev->CreateUnorderedAccessView(t.tex.Get(), nullptr, &t.uav), L"textura");
        if (rt) Checar(dev->CreateRenderTargetView(t.tex.Get(), nullptr, &t.rtv), L"textura");
        return t;
    }

    void Enviar(const Parametros& p)
    {
        D3D11_MAPPED_SUBRESOURCE m;
        Checar(ctx->Map(cb.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &m), L"buffer");
        memcpy(m.pData, &p, sizeof p);
        ctx->Unmap(cb.Get(), 0);
    }

    void Calcular(ID3D11ComputeShader* s, ID3D11ShaderResourceView** srv, UINT n, Textura& dest, const Parametros& p)
    {
        Enviar(p);
        ID3D11Buffer* b = cb.Get(); ID3D11SamplerState* sm = sampler.Get(); ID3D11UnorderedAccessView* u = dest.uav.Get();
        ctx->CSSetShader(s, nullptr, 0);
        ctx->CSSetConstantBuffers(0, 1, &b);
        ctx->CSSetSamplers(0, 1, &sm);
        ctx->CSSetShaderResources(0, n, srv);
        ctx->CSSetUnorderedAccessViews(0, 1, &u, nullptr);
        ctx->Dispatch((dest.l + 7) / 8, (dest.a + 7) / 8, 1);
        ID3D11ShaderResourceView* vazio[5]{}; u = nullptr;
        ctx->CSSetShaderResources(0, n, vazio);
        ctx->CSSetUnorderedAccessViews(0, 1, &u, nullptr);
    }

    void PrepararLuma(Quadro& q)
    {
        if (q.lumaPronta) return;
        for (int n = 0; n < NIVEIS; n++)
        {
            Parametros p = Base(0);
            p.destino[0] = float(q.luma[n].l); p.destino[1] = float(q.luma[n].a);
            ID3D11ShaderResourceView* srv[] = { n == 0 ? q.cor.srv.Get() : q.luma[n - 1].srv.Get() };
            Calcular(n == 0 ? csLumaCor.Get() : csLumaReduz.Get(), srv, 1, q.luma[n], p);
        }
        q.lumaPronta = true;
    }

    void Passe(ID3D11PixelShader* s, ID3D11ShaderResourceView** srv, UINT n, ID3D11RenderTargetView* destino, const RECT* r = nullptr)
    {
        ID3D11Buffer* b = cb.Get(); ID3D11SamplerState* sm = sampler.Get();
        D3D11_VIEWPORT vp{ 0, 0, float(l), float(a), 0, 1 };
        if (r) vp = { float(r->left), float(r->top), float(r->right - r->left), float(r->bottom - r->top), 0, 1 };
        ctx->OMSetRenderTargets(1, &destino, nullptr);
        ctx->RSSetViewports(1, &vp);
        ctx->RSSetState(raster.Get());
        ctx->IASetInputLayout(nullptr);
        ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        ctx->VSSetShader(vs.Get(), nullptr, 0);
        ctx->PSSetShader(s, nullptr, 0);
        ctx->PSSetConstantBuffers(0, 1, &b);
        ctx->PSSetSamplers(0, 1, &sm);
        ctx->PSSetShaderResources(0, n, srv);
        ctx->Draw(3, 0);
        ID3D11ShaderResourceView* vazio[5]{}; ID3D11RenderTargetView* nada = nullptr;
        ctx->PSSetShaderResources(0, n, vazio);
        ctx->OMSetRenderTargets(1, &nada, nullptr);
    }

    void Finalizar(ID3D11PixelShader* s, ID3D11ShaderResourceView** srv, UINT n, Parametros p, ID3D11RenderTargetView* destino, float nitidez)
    {
        p.nitidez = nitidez;
        Enviar(p);
        if (nitidez <= 0.001f) { Passe(s, srv, n, destino); return; }
        Passe(s, srv, n, intermediaria.rtv.Get());
        if (filtro != PADRAO) { Afiar(intermediaria, destino, RECT{ 0, 0, LONG(l), LONG(a) }, nitidez); return; }
        ID3D11ShaderResourceView* f[] = { intermediaria.srv.Get() };
        Passe(psNitidez.Get(), f, 1, destino);
    }

    void Recortar(Textura& origem, const RECT& r, ID3D11RenderTargetView* destino)
    {
        Enviar(NoRetangulo(r));
        ID3D11ShaderResourceView* srv[] = { origem.srv.Get() };
        Passe(psRecorte.Get(), srv, 1, destino, &r);
    }

    // Só nitidez (RCAS do FSR ou NVSharpen do NIS): `origem` já está no tamanho do retângulo r
    void Afiar(Textura& origem, ID3D11RenderTargetView* destino, const RECT& r, float nitidez)
    {
        if (filtro == FSR1)
        {
            ID3D11ShaderResourceView* srv[] = { origem.srv.Get() };
            if (nitidez >= NITIDEZ_EXTREMA)
            {
                // Extremo: o RCAS já está no máximo que a AMD considera natural; aqui ele passa duas vezes
                if (extra.l != origem.l || extra.a != origem.a) extra = Criar(origem.l, origem.a, DXGI_FORMAT_R8G8B8A8_UNORM, false, true, 1);
                const RECT todo{ 0, 0, LONG(origem.l), LONG(origem.a) };
                Parametros p1 = NoRetangulo(todo);
                p1.nitidez = 1.0f;
                Enviar(p1);
                Passe(psRcas.Get(), srv, 1, extra.rtv.Get(), &todo);
                srv[0] = extra.srv.Get();
            }
            Parametros p = NoRetangulo(r);
            p.nitidez = nitidez;
            Enviar(p);
            Passe(psRcas.Get(), srv, 1, destino, &r);
            return;
        }
        NISConfig nis{};
        NVSharpenUpdateConfig(nis, nitidez, 0, 0, origem.l, origem.a, origem.l, origem.a, 0, 0);
        PrepararMeio(origem.l, origem.a);
        CalcularNis(csNisNitidez.Get(), origem, nis, origem.l, origem.a, 32, 32);
        Recortar(meio, r, destino);
    }

    void PrepararMeio(UINT ml, UINT ma)
    {
        if (meio.l != ml || meio.a != ma) meio = Criar(ml, ma, DXGI_FORMAT_R8G8B8A8_UNORM, true, true, 1);
    }

    ComPtr<ID3D11ShaderResourceView> Tabela(const float* valores) // coeficientes do NIS: 8 por fase, 64 fases
    {
        D3D11_TEXTURE2D_DESC d{}; d.Width = 2; d.Height = 64; d.MipLevels = d.ArraySize = 1;
        d.Format = DXGI_FORMAT_R32G32B32A32_FLOAT; d.SampleDesc.Count = 1; d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        D3D11_SUBRESOURCE_DATA dados{ valores, 8 * sizeof(float), 0 };
        ComPtr<ID3D11Texture2D> tex; ComPtr<ID3D11ShaderResourceView> srv;
        Checar(dev->CreateTexture2D(&d, &dados, &tex), L"textura");
        Checar(dev->CreateShaderResourceView(tex.Get(), nullptr, &srv), L"textura");
        return srv;
    }

    void CalcularNis(ID3D11ComputeShader* s, Textura& origem, const NISConfig& cfg, UINT dl, UINT da, UINT bl, UINT ba)
    {
        D3D11_MAPPED_SUBRESOURCE m;
        Checar(ctx->Map(cbNis.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &m), L"buffer");
        memcpy(m.pData, &cfg, sizeof cfg);
        ctx->Unmap(cbNis.Get(), 0);
        ID3D11Buffer* b = cbNis.Get(); ID3D11SamplerState* sm = sampler.Get(); ID3D11UnorderedAccessView* u = meio.uav.Get();
        ID3D11ShaderResourceView* srv[] = { origem.srv.Get(), coefEscala.Get(), coefNitidez.Get() };
        ctx->CSSetShader(s, nullptr, 0);
        ctx->CSSetConstantBuffers(0, 1, &b);
        ctx->CSSetSamplers(0, 1, &sm);
        ctx->CSSetShaderResources(0, 3, srv);
        ctx->CSSetUnorderedAccessViews(0, 1, &u, nullptr);
        ctx->Dispatch((dl + bl - 1) / bl, (da + ba - 1) / ba, 1);
        ID3D11ShaderResourceView* vazio[3]{}; u = nullptr;
        ctx->CSSetShaderResources(0, 3, vazio);
        ctx->CSSetUnorderedAccessViews(0, 1, &u, nullptr);
    }
};

// ------------------------------------------------------------------ validação da janela do jogo
static bool ValidarJanela(HWND h, std::wstring& motivo)
{
    if (!h || !IsWindow(h)) { motivo = L"A janela escolhida não existe mais. Atualize a lista."; return false; }
    DWORD pid = 0; GetWindowThreadProcessId(h, &pid);
    if (pid == GetCurrentProcessId()) { motivo = L"Essa é a janela do próprio Roda Liso. Escolha a janela do jogo."; return false; }
    if (GetAncestor(h, GA_ROOT) != h) { motivo = L"Escolha a janela principal do jogo."; return false; }
    if (!IsWindowVisible(h)) { motivo = L"A janela do jogo está oculta."; return false; }
    if (IsIconic(h)) { motivo = L"O jogo está minimizado. Abra a janela dele e tente de novo."; return false; }
    DWORD oculta = 0; DwmGetWindowAttribute(h, DWMWA_CLOAKED, &oculta, sizeof oculta);
    if (oculta) { motivo = L"A janela do jogo está em outra área de trabalho ou suspensa."; return false; }
    RECT r{}; GetClientRect(h, &r);
    if (r.right < 320 || r.bottom < 200) { motivo = L"A janela é pequena demais (mínimo de 320x200)."; return false; }
    return true;
}

// ------------------------------------------------------------------ motor
static LRESULT CALLBACK ProcSobreposicao(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_NCHITTEST) return HTTRANSPARENT;
    if (m == WM_MOUSEACTIVATE) return MA_NOACTIVATE;
    return DefWindowProcW(h, m, w, l);
}

// Desenhos pequenos feitos pelo GDI (contador e cursor): um bitmap de 32 bits em memória
struct Tela2D
{
    HDC dc = nullptr; HBITMAP bmp = nullptr; uint32_t* px = nullptr; int l = 0, a = 0; HGDIOBJ antigo = nullptr;
    Tela2D(int largura, int altura) : l(largura), a(altura)
    {
        BITMAPINFO bi{}; bi.bmiHeader = { sizeof(BITMAPINFOHEADER), largura, -altura, 1, 32, BI_RGB };
        dc = CreateCompatibleDC(nullptr);
        bmp = dc ? CreateDIBSection(dc, &bi, DIB_RGB_COLORS, reinterpret_cast<void**>(&px), nullptr, 0) : nullptr;
        if (bmp) antigo = SelectObject(dc, bmp);
    }
    ~Tela2D() { if (antigo) SelectObject(dc, antigo); if (bmp) DeleteObject(bmp); if (dc) DeleteDC(dc); }
    Tela2D(const Tela2D&) = delete;
};

// Pede ao Windows prioridade de placa de vídeo para este processo, como o OBS faz. Sem isso, com o jogo usando 100%
// da GPU, os quadros gerados chegam atrasados à tela. Sem permissão o Windows recusa e tudo segue no normal.
static void PrioridadeGpu(int classe)
{
    using Fn = LONG(WINAPI*)(HANDLE, int);
    static const Fn definir = reinterpret_cast<Fn>(GetProcAddress(GetModuleHandleW(L"gdi32.dll"), "D3DKMTSetProcessSchedulingPriorityClass"));
    if (definir) definir(GetCurrentProcess(), classe);
}

static const int ID_ATALHO = 0x524C; // Ctrl+Alt+F9
static const int ID_GRAVAR = 0x524D; // Ctrl+Alt+G: grava os próximos quadros reais, para diagnóstico

static std::mutex mPasta;
static std::wstring pastaGravacao;

// Imagem BMP de 32 bits (de cima para baixo)
static bool SalvarBmp(const std::wstring& caminho, const uint8_t* px, UINT passo, UINT l, UINT a)
{
    FILE* f = nullptr;
    if (_wfopen_s(&f, caminho.c_str(), L"wb") || !f) return false;
    BITMAPINFOHEADER bi{ sizeof(BITMAPINFOHEADER), LONG(l), -LONG(a), 1, 32, BI_RGB };
    BITMAPFILEHEADER bf{ 0x4D42, DWORD(sizeof bf + sizeof bi + size_t(l) * a * 4), 0, 0, DWORD(sizeof bf + sizeof bi) };
    bool ok = fwrite(&bf, sizeof bf, 1, f) == 1 && fwrite(&bi, sizeof bi, 1, f) == 1;
    for (UINT y = 0; ok && y < a; y++) ok = fwrite(px + size_t(y) * passo, 4, l, f) == l;
    return fclose(f) == 0 && ok;
}
static const int HISTORICO = 5;

class Motor
{
public:
    ~Motor() { Parar(); }

    int Iniciar(HWND alvo, const RLConfig& c)
    {
        std::lock_guard<std::mutex> g(mControle);
        PararInterno();
        std::wstring motivo;
        if (!ValidarJanela(alvo, motivo)) { Mensagem(ERRO, E_INVALIDARG, motivo); return 0; }
        mAlvo = alvo;
        { std::lock_guard<std::mutex> s(mStatus); status = {}; status.tamanho = sizeof status; config = c; }
        Mensagem(INICIANDO, S_OK, L"Iniciando a captura...");
        simularPerda = false;
        ResetEvent(evParar);
        linha = std::thread([this] { Executar(); });
        return 1;
    }

    void Parar() { std::lock_guard<std::mutex> g(mControle); PararInterno(); }

    void Configurar(const RLConfig& c) { std::lock_guard<std::mutex> s(mStatus); config = c; }
    RLStatus Status() { std::lock_guard<std::mutex> s(mStatus); status.tamanho = sizeof status; return status; }
    void SimularPerda() { simularPerda = true; }

private:
    std::mutex mControle, mStatus;
    std::thread linha;
    HANDLE evParar = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    HANDLE evQuadro = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    std::atomic<bool> simularPerda{ false };
    HWND mAlvo = nullptr;
    RLConfig config{};
    RLStatus status{};

    void PararInterno()
    {
        if (!linha.joinable()) return;
        SetEvent(evParar);
        linha.join();
    }

    void Mensagem(Estado e, HRESULT hr, const std::wstring& m)
    {
        std::lock_guard<std::mutex> s(mStatus);
        status.estado = e; status.hr = hr;
        wcsncpy_s(status.mensagem, m.c_str(), _TRUNCATE);
    }

    bool Encerrando(DWORD ms = 0) { return WaitForSingleObject(evParar, ms) == WAIT_OBJECT_0; }

    // Laço externo: se a GPU for reiniciada (driver atualizado, TDR), recria tudo e continua.
    void Executar()
    {
        SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        SetThreadDescription(GetCurrentThread(), L"RodaLiso.GeradorDeQuadros");
        // Mantém o COM (MTA) vivo até o fim do processo. Encerrá-lo ao desligar descarregaria a DLL de captura do
        // Windows enquanto ainda existem objetos dela em cache, e o programa cairia.
        static const HRESULT com = [] { CO_MTA_USAGE_COOKIE c; return CoIncrementMTAUsage(&c); }();
        (void)com;
        int falhasSeguidas = 0;
        while (!Encerrando())
        {
            double inicio = Agora();
            HRESULT hr = S_OK; std::wstring onde;
            try
            {
                Sessao s(*this);
                s.Rodar();
                break; // terminou normalmente: a mensagem final já foi definida
            }
            catch (const ErroHR& e) { hr = e.hr; onde = e.onde; }
            catch (const winrt::hresult_error& e) { hr = e.code(); onde = L"captura"; }
            catch (const std::exception&) { hr = E_FAIL; onde = L"memória"; }
            if (Agora() - inicio > 10.0) falhasSeguidas = 0;
            falhasSeguidas++;
            if (!GpuPerdida(hr) || falhasSeguidas > 3)
            {
                wchar_t b[256];
                swprintf_s(b, L"O gerador foi desligado com segurança (%s, código 0x%08X). O jogo não foi afetado.", onde.c_str(), unsigned(hr));
                Mensagem(ERRO, hr, b);
                break;
            }
            { std::lock_guard<std::mutex> g(mStatus); status.recuperacoes++; }
            Mensagem(INICIANDO, hr, L"A placa de vídeo foi reiniciada; religando o gerador...");
            if (Encerrando(500u * falhasSeguidas)) break;
        }
        {
            std::lock_guard<std::mutex> g(mStatus);
            status.fps_base = status.fps_saida = 0;
            if (status.estado != ERRO && status.estado != PARADO) { status.estado = PARADO; wcscpy_s(status.mensagem, L"Desligado."); }
        }
    }

    // Tudo o que depende da GPU vive aqui: o destrutor libera na ordem certa mesmo quando há exceção.
    struct Sessao
    {
        Motor& m;
        HWND alvo, janela = nullptr;
        bool atalho = false, visivel = false, alvoAtivo = false;
        bool temVez = false;
        HANDLE vez = nullptr; // sinalizado quando a fila de exibição aceita o próximo quadro
        ComPtr<ID3D11Device> dev; ComPtr<ID3D11DeviceContext> ctx;
        ComPtr<IDXGIOutput> saida; HMONITOR monitor = nullptr;
        ComPtr<IDXGISwapChain1> cadeia; ComPtr<ID3D11RenderTargetView> rtv;
        ComPtr<IDCompositionDevice> comp; ComPtr<IDCompositionTarget> compAlvo; ComPtr<IDCompositionVisual> visual;
        Interpolador interp;
        Quadro hist[HISTORICO]; uint64_t total = 0;

        wgd::Direct3D11::IDirect3DDevice devRt{ nullptr };
        wgc::GraphicsCaptureItem item{ nullptr };
        wgc::Direct3D11CaptureFramePool pool{ nullptr };
        wgc::GraphicsCaptureSession sessao{ nullptr };
        winrt::event_token tQuadro{};
        winrt::Windows::Graphics::SizeInt32 tamPool{};
        HANDLE mmcss = nullptr;

        RECT area{};              // área do jogo na tela (sem barra de título)
        RECT moldura{};           // nossa janela, em coordenadas da tela
        RECT imagem{};            // onde a imagem do jogo é desenhada dentro da nossa janela
        bool ampliada = false;    // imagem maior que o jogo (tela cheia)
        ComPtr<ID3D11Texture2D> texContador; SIZE tamContador{}; std::wstring textoContador;
        ComPtr<ID3D11ShaderResourceView> srvCursor; HCURSOR cursorPronto = nullptr; SIZE tamCursor{}; POINT quente{};
        bool lupa = false, cursorEscondido = false, cursorPreso = false, desenharCursor = false, cursorMudou = false;
        POINT cursorEm{};
        double hz = 60;
        double ultimoBruto = 0, periodo = 0;
        std::vector<double> intervalos;
        double posAnterior = -1; bool temPos = false;
        // medidas
        double janelaFps = 0; uint32_t nCap = 0, nSaida = 0;
        std::vector<ComPtr<ID3D11Texture2D>> gravados; std::vector<double> horarios;
        size_t aGravar = 0; std::wstring aviso; double avisoAte = 0;
        struct Medida { ComPtr<ID3D11Query> junto, ini, fim; bool ativa = false; } medidas[4];
        int iMedida = 0; float msGpu = 0;

        explicit Sessao(Motor& mm) : m(mm), alvo(mm.mAlvo) {}

        ~Sessao()
        {
            try
            {
                if (pool) pool.FrameArrived(tQuadro);
                if (sessao) sessao.Close();
                if (pool) pool.Close();
            }
            catch (...) {}
            SoltarCursor();
            if (lupa) MagUninitialize();
            PrioridadeGpu(2 /* normal */);
            if (janela) ShowWindow(janela, SW_HIDE);
            if (compAlvo) compAlvo->SetRoot(nullptr);
            if (comp) comp->Commit();
            if (ctx) { ctx->ClearState(); ctx->Flush(); }
            if (mmcss) AvRevertMmThreadCharacteristics(mmcss);
            if (atalho) UnregisterHotKey(janela, ID_ATALHO);
            if (janela) UnregisterHotKey(janela, ID_GRAVAR);
            if (janela) DestroyWindow(janela);
            if (vez) CloseHandle(vez);
        }

        void CriarDispositivo()
        {
            monitor = MonitorFromWindow(alvo, MONITOR_DEFAULTTONEAREST);
            ComPtr<IDXGIFactory1> fab; ComPtr<IDXGIAdapter1> escolhido;
            Checar(CreateDXGIFactory1(IID_PPV_ARGS(&fab)), L"DXGI");
            ComPtr<IDXGIAdapter1> ad;
            for (UINT i = 0; fab->EnumAdapters1(i, ad.ReleaseAndGetAddressOf()) == S_OK; i++)
            {
                ComPtr<IDXGIOutput> o;
                for (UINT j = 0; ad->EnumOutputs(j, o.ReleaseAndGetAddressOf()) == S_OK; j++)
                {
                    DXGI_OUTPUT_DESC d; o->GetDesc(&d);
                    if (d.Monitor == monitor) { saida = o; escolhido = ad; }
                }
            }
            const D3D_FEATURE_LEVEL fl[] = { D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0 };
            HRESULT hr = D3D11CreateDevice(escolhido.Get(), escolhido ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE, nullptr,
                D3D11_CREATE_DEVICE_BGRA_SUPPORT, fl, 2, D3D11_SDK_VERSION, &dev, nullptr, &ctx);
            Checar(hr, L"a placa de vídeo precisa de DirectX 11");
            ComPtr<ID3D11Multithread> mt; if (SUCCEEDED(ctx.As(&mt))) mt->SetMultithreadProtected(TRUE);
            ComPtr<IDXGIDevice1> dx; Checar(dev.As(&dx), L"DXGI");
            dx->SetMaximumFrameLatency(1);
            dx->SetGPUThreadPriority(7); // se o jogo ocupa 100% da GPU, o nosso trabalho (curto) passa na frente
            ComPtr<IDXGIAdapter> usado; DXGI_ADAPTER_DESC desc{};
            if (SUCCEEDED(dx->GetAdapter(&usado))) usado->GetDesc(&desc);
            // 5 = tempo real. Nas placas NVIDIA essa classe causa travamentos conhecidos, então fica em 4 = alta.
            PrioridadeGpu(desc.VendorId == 0x10DE ? 4 : 5);
            { std::lock_guard<std::mutex> g(m.mStatus); wcscpy_s(m.status.gpu, desc.Description); }
            winrt::com_ptr<::IInspectable> insp;
            Checar(CreateDirect3D11DeviceFromDXGIDevice(dx.Get(), insp.put()), L"captura");
            devRt = insp.as<wgd::Direct3D11::IDirect3DDevice>();
            interp.Iniciar(dev.Get(), ctx.Get());
            for (auto& q : medidas)
            {
                D3D11_QUERY_DESC d{ D3D11_QUERY_TIMESTAMP_DISJOINT, 0 }; dev->CreateQuery(&d, &q.junto);
                d.Query = D3D11_QUERY_TIMESTAMP; dev->CreateQuery(&d, &q.ini); dev->CreateQuery(&d, &q.fim);
            }
            AtualizarHz();
        }

        void AtualizarHz()
        {
            MONITORINFOEXW mi{}; mi.cbSize = sizeof mi;
            DEVMODEW dm{}; dm.dmSize = sizeof dm;
            if (GetMonitorInfoW(monitor, &mi) && EnumDisplaySettingsW(mi.szDevice, ENUM_CURRENT_SETTINGS, &dm) && dm.dmDisplayFrequency > 1)
                hz = dm.dmDisplayFrequency;
            std::lock_guard<std::mutex> g(m.mStatus); m.status.hz_monitor = float(hz);
        }

        RECT AreaDoJogo() const
        {
            RECT r{}; GetClientRect(alvo, &r);
            POINT p{ 0, 0 }; ClientToScreen(alvo, &p);
            OffsetRect(&r, p.x, p.y);
            return r;
        }

        // Decide o tamanho da nossa janela e onde a imagem fica nela
        void Enquadrar(bool cheia, RECT& mold, RECT& img) const
        {
            const LONG l = area.right - area.left, a = area.bottom - area.top;
            MONITORINFO mi{}; mi.cbSize = sizeof mi;
            if (cheia && l > 0 && a > 0 && GetMonitorInfoW(monitor, &mi))
            {
                mold = mi.rcMonitor;
                const LONG ml = mold.right - mold.left, ma = mold.bottom - mold.top;
                const double f = std::min(double(ml) / l, double(ma) / a);
                const LONG il = std::min<LONG>(ml, std::lround(l * f)), ia = std::min<LONG>(ma, std::lround(a * f));
                img = { (ml - il) / 2, (ma - ia) / 2, (ml - il) / 2 + il, (ma - ia) / 2 + ia };
            }
            else { mold = area; img = { 0, 0, l, a }; }
        }

        bool TelaCheia() { std::lock_guard<std::mutex> g(m.mStatus); return m.config.tela_cheia != 0; }

        void CriarJanela()
        {
            static const wchar_t* CLASSE = L"RodaLisoGeradorDeQuadros";
            HMODULE eu = nullptr;
            GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, reinterpret_cast<LPCWSTR>(&ProcSobreposicao), &eu);
            WNDCLASSEXW wc{ sizeof wc }; wc.lpfnWndProc = ProcSobreposicao; wc.hInstance = eu; wc.lpszClassName = CLASSE;
            RegisterClassExW(&wc); // já registrada em uma sessão anterior: sem problema
            area = AreaDoJogo();
            Enquadrar(TelaCheia(), moldura, imagem);
            janela = CreateWindowExW(WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_NOREDIRECTIONBITMAP,
                CLASSE, L"Roda Liso - Gerador de Quadros", WS_POPUP, moldura.left, moldura.top, moldura.right - moldura.left, moldura.bottom - moldura.top, nullptr, nullptr, eu, nullptr);
            if (!janela) throw ErroHR{ HRESULT_FROM_WIN32(GetLastError()), L"janela" };
            atalho = RegisterHotKey(janela, ID_ATALHO, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_F9) != 0;
            RegisterHotKey(janela, ID_GRAVAR, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 'G'); // sem tecla F: em notebook elas pedem Fn
        }

        void CriarSaida()
        {
            UINT l = UINT(moldura.right - moldura.left), a = UINT(moldura.bottom - moldura.top);
            const UINT jl = UINT(area.right - area.left), ja = UINT(area.bottom - area.top);
            // também vale quando só centraliza (jogo com a largura da tela e altura menor, ou o contrário)
            ampliada = UINT(imagem.right - imagem.left) > jl + 2 || UINT(imagem.bottom - imagem.top) > ja + 2
                    || imagem.left > 0 || imagem.top > 0;
            ComPtr<IDXGIDevice> dx; Checar(dev.As(&dx), L"DXGI");
            if (!cadeia)
            {
                ComPtr<IDXGIAdapter> ad; ComPtr<IDXGIFactory2> fab;
                Checar(dx->GetAdapter(&ad), L"DXGI"); Checar(ad->GetParent(IID_PPV_ARGS(&fab)), L"DXGI");
                DXGI_SWAP_CHAIN_DESC1 d{};
                d.Width = l; d.Height = a; d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1;
                d.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT; d.BufferCount = 3;
                d.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
                // fila de um quadro por atualização do monitor: nenhum quadro é descartado por chegar junto de outro
                d.Flags = DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT;
                // alfa pré-multiplicado: o Windows nunca considera o jogo "coberto", então ele não para de desenhar
                d.AlphaMode = DXGI_ALPHA_MODE_PREMULTIPLIED;
                Checar(fab->CreateSwapChainForComposition(dev.Get(), &d, nullptr, &cadeia), L"saída de vídeo");
                Checar(DCompositionCreateDevice(dx.Get(), IID_PPV_ARGS(&comp)), L"composição");
                Checar(comp->CreateTargetForHwnd(janela, TRUE, &compAlvo), L"composição");
                Checar(comp->CreateVisual(&visual), L"composição");
                Checar(visual->SetContent(cadeia.Get()), L"composição");
                Checar(compAlvo->SetRoot(visual.Get()), L"composição");
                Checar(comp->Commit(), L"composição");
                ComPtr<IDXGISwapChain2> c2; Checar(cadeia.As(&c2), L"saída de vídeo");
                c2->SetMaximumFrameLatency(1);
                vez = c2->GetFrameLatencyWaitableObject();
            }
            else
            {
                rtv.Reset(); ctx->ClearState(); ctx->Flush();
                Checar(cadeia->ResizeBuffers(0, l, a, DXGI_FORMAT_UNKNOWN, DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT), L"saída de vídeo");
            }
            ComPtr<ID3D11Texture2D> bb;
            Checar(cadeia->GetBuffer(0, IID_PPV_ARGS(&bb)), L"saída de vídeo");
            Checar(dev->CreateRenderTargetView(bb.Get(), nullptr, &rtv), L"saída de vídeo");
            interp.Redimensionar(jl, ja);
            for (auto& q : hist) q = interp.CriarQuadro();
            Reiniciar();
            std::lock_guard<std::mutex> g(m.mStatus);
            m.status.largura = int(jl); m.status.altura = int(ja);
            m.status.saida_largura = int(imagem.right - imagem.left); m.status.saida_altura = int(imagem.bottom - imagem.top);
        }

        void Reiniciar() { total = 0; intervalos.clear(); periodo = 0; ultimoBruto = 0; temPos = false; }

        void CriarCaptura()
        {
            if (!wgc::GraphicsCaptureSession::IsSupported()) throw ErroHR{ E_NOTIMPL, L"este Windows não tem captura de janelas" };
            auto interop = winrt::get_activation_factory<wgc::GraphicsCaptureItem, IGraphicsCaptureItemInterop>();
            Checar(interop->CreateForWindow(alvo, winrt::guid_of<wgc::GraphicsCaptureItem>(), winrt::put_abi(item)), L"captura da janela");
            tamPool = item.Size();
            pool = wgc::Direct3D11CaptureFramePool::CreateFreeThreaded(devRt, wgd::DirectXPixelFormat::B8G8R8A8UIntNormalized, 3, tamPool);
            HANDLE ev = m.evQuadro;
            tQuadro = pool.FrameArrived([ev](auto&&, auto&&) { SetEvent(ev); });
            sessao = pool.CreateCaptureSession(item);
            sessao.IsCursorCaptureEnabled(false); // o cursor do Windows já aparece por cima
            using winrt::Windows::Foundation::Metadata::ApiInformation;
            const wchar_t* T = L"Windows.Graphics.Capture.GraphicsCaptureSession";
            try { if (ApiInformation::IsPropertyPresent(T, L"IsBorderRequired")) sessao.IsBorderRequired(false); } catch (...) {}
            try { if (ApiInformation::IsPropertyPresent(T, L"MinUpdateInterval")) sessao.MinUpdateInterval(std::chrono::milliseconds(1)); } catch (...) {}
            sessao.StartCapture();
        }

        // Copia os quadros novos para o histórico (continuam na GPU)
        void ReceberQuadros()
        {
            for (auto f = pool.TryGetNextFrame(); f; f = pool.TryGetNextFrame())
            {
                auto tam = f.ContentSize();
                if (tam.Width != tamPool.Width || tam.Height != tamPool.Height)
                {
                    tamPool = tam;
                    f.Close();
                    if (tam.Width > 0 && tam.Height > 0) pool.Recreate(devRt, wgd::DirectXPixelFormat::B8G8R8A8UIntNormalized, 3, tamPool);
                    Reiniciar();
                    return;
                }
                double bruto = std::chrono::duration<double>(f.SystemRelativeTime()).count();
                if (ultimoBruto > 0 && bruto <= ultimoBruto) { f.Close(); continue; }

                // a captura inclui a moldura da janela: recorta só a área do jogo
                RECT mold{};
                if (FAILED(DwmGetWindowAttribute(alvo, DWMWA_EXTENDED_FRAME_BOUNDS, &mold, sizeof mold))) GetWindowRect(alvo, &mold);
                auto acesso = f.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
                ComPtr<ID3D11Texture2D> tex;
                Checar(acesso->GetInterface(IID_PPV_ARGS(&tex)), L"captura");
                D3D11_TEXTURE2D_DESC d; tex->GetDesc(&d);
                LONG dx = std::max(0L, area.left - mold.left), dy = std::max(0L, area.top - mold.top);
                D3D11_BOX cx{ UINT(dx), UINT(dy), 0, std::min<UINT>(UINT(dx) + interp.l, d.Width), std::min<UINT>(UINT(dy) + interp.a, d.Height), 1 };
                if (cx.right <= cx.left || cx.bottom <= cx.top) { f.Close(); continue; }
                Quadro& q = hist[total % HISTORICO];
                ctx->CopySubresourceRegion(q.cor.tex.Get(), 0, 0, 0, 0, tex.Get(), 0, &cx);
                q.lumaPronta = false;
                q.numero = total;
                MarcarTempo(q, bruto);
                f.Close();
                if (aGravar) Guardar(q, bruto);
                total++; nCap++;
                std::lock_guard<std::mutex> g(m.mStatus); m.status.capturados++;
            }
        }

        void Avisar(const std::wstring& texto) { aviso = texto; avisoAte = Agora() + 8; m.Mensagem(ATIVO, S_OK, texto); }

        // Os quadros ficam na placa de vídeo enquanto grava, para não atrapalhar o ritmo; o disco fica para o fim
        void ComecarGravacao()
        {
            if (aGravar || !alvoAtivo) return;
            D3D11_TEXTURE2D_DESC d; hist[0].cor.tex->GetDesc(&d);
            d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ; d.MiscFlags = 0;
            const size_t cabem = std::min<size_t>(90, (size_t(400) << 20) / (size_t(d.Width) * d.Height * 4));
            gravados.clear(); horarios.clear();
            for (size_t i = 0; i < cabem; i++)
            {
                ComPtr<ID3D11Texture2D> t;
                if (FAILED(dev->CreateTexture2D(&d, nullptr, &t))) break;
                gravados.push_back(t);
            }
            aGravar = gravados.size();
            MessageBeep(aGravar ? MB_ICONASTERISK : MB_ICONHAND); // quem está jogando ouve que o atalho pegou
            Avisar(aGravar ? L"Gravando quadros para diagnóstico..." : L"Sem memória para gravar.");
            if (aGravar) MontarContador(L"GRAVANDO...");
        }

        void Guardar(const Quadro& q, double quando)
        {
            D3D11_TEXTURE2D_DESC a, b; q.cor.tex->GetDesc(&a); gravados[0]->GetDesc(&b);
            if (a.Width != b.Width || a.Height != b.Height) { aGravar = 0; gravados.clear(); Avisar(L"Gravação cancelada: a janela mudou de tamanho."); return; }
            ctx->CopyResource(gravados[horarios.size()].Get(), q.cor.tex.Get());
            horarios.push_back(quando);
            if (horarios.size() >= aGravar) SalvarGravacao();
        }

        void SalvarGravacao()
        {
            aGravar = 0;
            std::wstring pasta; { std::lock_guard<std::mutex> g(mPasta); pasta = pastaGravacao; }
            bool ok = !pasta.empty();
            if (ok)
            {
                Mostrar(false); // salvar leva alguns segundos: melhor mostrar o jogo do que uma imagem parada
                CreateDirectoryW(pasta.c_str(), nullptr);
                SYSTEMTIME t; GetLocalTime(&t);
                wchar_t nome[64];
                swprintf_s(nome, L"\\%04d%02d%02d-%02d%02d%02d", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond);
                pasta += nome;
                CreateDirectoryW(pasta.c_str(), nullptr);
                FILE* tempos = nullptr;
                ok = !_wfopen_s(&tempos, (pasta + L"\\tempos.txt").c_str(), L"w") && tempos;
                for (size_t i = 0; ok && i < horarios.size(); i++)
                {
                    D3D11_MAPPED_SUBRESOURCE mr{}; D3D11_TEXTURE2D_DESC d; gravados[i]->GetDesc(&d);
                    ok = SUCCEEDED(ctx->Map(gravados[i].Get(), 0, D3D11_MAP_READ, 0, &mr));
                    if (!ok) break;
                    wchar_t arq[32]; swprintf_s(arq, L"\\q%03zu.bmp", i);
                    ok = SalvarBmp(pasta + arq, static_cast<const uint8_t*>(mr.pData), mr.RowPitch, d.Width, d.Height);
                    ctx->Unmap(gravados[i].Get(), 0);
                    fprintf(tempos, "%zu %.6f\n", i, horarios[i] - horarios[0]);
                }
                if (tempos) fclose(tempos);
            }
            Avisar(ok ? L"Gravação salva: " + std::to_wstring(horarios.size()) + L" quadros em " + pasta
                      : L"Não consegui salvar a gravação (verifique o espaço em disco).");
            MessageBeep(ok ? MB_ICONASTERISK : MB_ICONHAND);
            gravados.clear(); horarios.clear(); textoContador.clear();
            Reiniciar();
        }

        // Suaviza os horários de chegada: a captura arredonda para a atualização do monitor e isso causaria trepidação
        void MarcarTempo(Quadro& q, double bruto)
        {
            double dif = bruto - ultimoBruto;
            bool continuo = ultimoBruto > 0 && dif < 0.25;
            ultimoBruto = bruto;
            if (!continuo) { intervalos.clear(); periodo = 0; temPos = false; total = 0; q.numero = 0; q.instante = bruto;
                             if (&q != &hist[0]) std::swap(q, hist[0]); return; }
            intervalos.push_back(dif);
            if (intervalos.size() > 24) intervalos.erase(intervalos.begin());
            double media = 0; for (double v : intervalos) media += v;
            periodo = media / double(intervalos.size());
            double previsto = hist[(total - 1) % HISTORICO].instante + periodo;
            double erro = bruto - previsto;
            q.instante = std::abs(erro) < 0.75 * periodo ? previsto + 0.15 * erro : bruto;
        }

        bool SincronizarJanela()
        {
            RECT r = AreaDoJogo();
            if (r.right - r.left < 64 || r.bottom - r.top < 64) return false;
            HMONITOR mo = MonitorFromWindow(alvo, MONITOR_DEFAULTTONEAREST);
            if (mo != monitor) throw ErroHR{ DXGI_ERROR_DEVICE_RESET, L"mudança de monitor" }; // recria tudo no monitor novo
            const RECT anterior = area;
            area = r;
            RECT mold, img;
            Enquadrar(TelaCheia(), mold, img);
            const bool tamanho = (r.right - r.left) != (anterior.right - anterior.left) || (r.bottom - r.top) != (anterior.bottom - anterior.top);
            if (tamanho || !EqualRect(&mold, &moldura) || !EqualRect(&img, &imagem))
            {
                const bool refazer = tamanho || !EqualRect(&img, &imagem)
                    || (mold.right - mold.left) != (moldura.right - moldura.left) || (mold.bottom - mold.top) != (moldura.bottom - moldura.top);
                moldura = mold; imagem = img;
                SetWindowPos(janela, HWND_TOPMOST, mold.left, mold.top, mold.right - mold.left, mold.bottom - mold.top, SWP_NOACTIVATE);
                if (refazer) CriarSaida();
            }
            return true;
        }

        void SoltarCursor()
        {
            if (cursorEscondido) { MagShowSystemCursor(TRUE); cursorEscondido = false; }
            if (cursorPreso) { ClipCursor(nullptr); cursorPreso = false; }
            desenharCursor = false;
        }

        // Transforma o cursor atual em textura. Desenha sobre preto e sobre branco para descobrir a transparência.
        bool PrepararCursor(HCURSOR h)
        {
            if (h == cursorPronto) return srvCursor != nullptr;
            cursorPronto = h; srvCursor.Reset();
            ICONINFO ii{};
            if (!GetIconInfo(h, &ii)) return false;
            quente = { LONG(ii.xHotspot), LONG(ii.yHotspot) };
            BITMAP bm{};
            GetObjectW(ii.hbmColor ? ii.hbmColor : ii.hbmMask, sizeof bm, &bm);
            const int cl = bm.bmWidth, ca = ii.hbmColor ? bm.bmHeight : bm.bmHeight / 2;
            if (ii.hbmColor) DeleteObject(ii.hbmColor);
            if (ii.hbmMask) DeleteObject(ii.hbmMask);
            if (cl < 1 || ca < 1 || cl > 256 || ca > 256) return false;
            Tela2D preto(cl, ca), branco(cl, ca);
            if (!preto.px || !branco.px) return false;
            memset(preto.px, 0, size_t(cl) * ca * 4); memset(branco.px, 0xFF, size_t(cl) * ca * 4);
            DrawIconEx(preto.dc, 0, 0, h, cl, ca, 0, nullptr, DI_NORMAL);
            DrawIconEx(branco.dc, 0, 0, h, cl, ca, 0, nullptr, DI_NORMAL);
            GdiFlush();
            std::vector<uint32_t> px(size_t(cl) * ca);
            for (size_t i = 0; i < px.size(); i++)
            {
                const int dif = int((branco.px[i] >> 8) & 0xFF) - int((preto.px[i] >> 8) & 0xFF);
                const uint32_t alfa = uint32_t(std::clamp(255 - dif, 0, 255));
                px[i] = (preto.px[i] & 0x00FFFFFF) | (alfa << 24);
            }
            D3D11_TEXTURE2D_DESC d{}; d.Width = UINT(cl); d.Height = UINT(ca); d.MipLevels = d.ArraySize = 1;
            d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1; d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
            D3D11_SUBRESOURCE_DATA dados{ px.data(), UINT(cl) * 4, 0 };
            ComPtr<ID3D11Texture2D> tex;
            if (FAILED(dev->CreateTexture2D(&d, &dados, &tex)) || FAILED(dev->CreateShaderResourceView(tex.Get(), nullptr, &srvCursor))) return false;
            tamCursor = { cl, ca };
            return true;
        }

        // Na tela cheia o jogo continua pequeno por baixo: prende o mouse nele e desenha o cursor onde ele aparece
        void CuidarDoCursor()
        {
            const bool antes = desenharCursor; const POINT onde = cursorEm; const HCURSOR qual = cursorPronto;
            HWND frente = GetForegroundWindow();
            const bool usando = ampliada && visivel && frente && (frente == alvo || GetAncestor(frente, GA_ROOTOWNER) == alvo);
            if (!usando) SoltarCursor();
            else
            {
                if (ClipCursor(&area)) cursorPreso = true;
                CURSORINFO ci{ sizeof ci };
                const bool mostra = GetCursorInfo(&ci) && (ci.flags & CURSOR_SHOWING) && ci.hCursor && PtInRect(&area, ci.ptScreenPos);
                if (mostra && !lupa) lupa = MagInitialize() != FALSE;
                desenharCursor = mostra && lupa && PrepararCursor(ci.hCursor);
                if (desenharCursor)
                {
                    cursorEm = ci.ptScreenPos;
                    if (!cursorEscondido) cursorEscondido = MagShowSystemCursor(FALSE) != FALSE;
                }
                else if (cursorEscondido) { MagShowSystemCursor(TRUE); cursorEscondido = false; }
            }
            if (antes != desenharCursor || (desenharCursor && (onde.x != cursorEm.x || onde.y != cursorEm.y || qual != cursorPronto)))
                cursorMudou = true;
        }

        void PorCursor()
        {
            if (!desenharCursor || !srvCursor) return;
            const double f = double(imagem.right - imagem.left) / double(std::max(1L, area.right - area.left));
            const LONG x = imagem.left + std::lround((cursorEm.x - area.left - quente.x) * f);
            const LONG y = imagem.top + std::lround((cursorEm.y - area.top - quente.y) * f);
            interp.DesenharCursor(srvCursor.Get(), rtv.Get(), RECT{ x, y, x + std::lround(tamCursor.cx * f), y + std::lround(tamCursor.cy * f) });
        }

        void MontarContador(const std::wstring& texto)
        {
            if (texto == textoContador && texContador) return;
            textoContador = texto; texContador.Reset();
            const int alturaFonte = std::max(18, int(moldura.bottom - moldura.top) / 45);
            HFONT fonte = CreateFontW(-alturaFonte, 0, 0, 0, FW_BOLD, FALSE, FALSE, FALSE, DEFAULT_CHARSET, OUT_DEFAULT_PRECIS,
                CLIP_DEFAULT_PRECIS, ANTIALIASED_QUALITY, DEFAULT_PITCH, L"Segoe UI");
            SIZE sz{};
            { Tela2D medir(1, 1); HGDIOBJ f0 = SelectObject(medir.dc, fonte); GetTextExtentPoint32W(medir.dc, texto.c_str(), int(texto.size()), &sz); SelectObject(medir.dc, f0); }
            const int margem = alturaFonte / 3;
            Tela2D t(int(sz.cx) + 2 * margem, int(sz.cy) + margem);
            if (t.px && sz.cx > 0)
            {
                RECT tudo{ 0, 0, t.l, t.a };
                FillRect(t.dc, &tudo, static_cast<HBRUSH>(GetStockObject(BLACK_BRUSH)));
                HGDIOBJ f0 = SelectObject(t.dc, fonte);
                SetBkMode(t.dc, TRANSPARENT); SetTextColor(t.dc, RGB(90, 255, 120));
                TextOutW(t.dc, margem, margem / 2, texto.c_str(), int(texto.size()));
                SelectObject(t.dc, f0);
                GdiFlush();
                for (int i = 0; i < t.l * t.a; i++) t.px[i] |= 0xFF000000u;
                D3D11_TEXTURE2D_DESC d{}; d.Width = UINT(t.l); d.Height = UINT(t.a); d.MipLevels = d.ArraySize = 1;
                d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1; d.BindFlags = D3D11_BIND_SHADER_RESOURCE;
                D3D11_SUBRESOURCE_DATA dados{ t.px, UINT(t.l) * 4, 0 };
                if (SUCCEEDED(dev->CreateTexture2D(&d, &dados, &texContador))) tamContador = { t.l, t.a };
            }
            DeleteObject(fonte);
        }

        void PorContador()
        {
            if (!texContador) return;
            const UINT x = UINT(imagem.left) + 8, y = UINT(imagem.top) + 8;
            if (x + tamContador.cx > UINT(moldura.right - moldura.left) || y + tamContador.cy > UINT(moldura.bottom - moldura.top)) return;
            ComPtr<ID3D11Texture2D> bb;
            if (SUCCEEDED(cadeia->GetBuffer(0, IID_PPV_ARGS(&bb))))
                ctx->CopySubresourceRegion(bb.Get(), 0, x, y, 0, texContador.Get(), 0, nullptr);
        }

        void Mostrar(bool v)
        {
            if (v == visivel) return;
            if (!v) SoltarCursor();
            visivel = v;
            if (v) SetWindowPos(janela, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW);
            else ShowWindow(janela, SW_HIDE);
        }

        void EsperarVblank()
        {
            double ini = Agora();
            HRESULT hr = saida ? saida->WaitForVBlank() : E_FAIL;
            double gasto = Agora() - ini;
            if (FAILED(hr) || gasto < 0.0002) Sleep(1); // monitor desligado ou sem suporte: não gira em falso
        }

        void LerMedidas()
        {
            for (auto& q : medidas)
            {
                if (!q.ativa) continue;
                D3D11_QUERY_DATA_TIMESTAMP_DISJOINT d; UINT64 i = 0, f = 0;
                if (ctx->GetData(q.junto.Get(), &d, sizeof d, D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK) continue;
                if (ctx->GetData(q.ini.Get(), &i, sizeof i, D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK) continue;
                if (ctx->GetData(q.fim.Get(), &f, sizeof f, D3D11_ASYNC_GETDATA_DONOTFLUSH) != S_OK) continue;
                q.ativa = false;
                if (!d.Disjoint && d.Frequency && f > i)
                {
                    float ms = float(double(f - i) * 1000.0 / double(d.Frequency));
                    msGpu = msGpu == 0 ? ms : msGpu * 0.9f + ms * 0.1f;
                }
            }
        }

        // Escolhe e apresenta o conteúdo deste intervalo do monitor
        void Apresentar(const RLConfig& c)
        {
            if (total == 0) return;
            const uint64_t novo = total - 1;
            const uint64_t velho = total > HISTORICO ? total - HISTORICO : 0;
            double passo = 1.0 / hz;
            bool gera = c.multiplicador != 1 && total >= 2 && periodo > 0 && 1.0 / periodo < hz * 0.97;
            // multiplicador fixo só se couber no monitor; senão preenche exatamente a taxa do monitor
            int mult = c.multiplicador;
            if (mult > 1 && mult / std::max(periodo, 1e-6) > hz * 1.05) mult = 0;

            double pos; // posição no histórico, em quadros: 12.5 = metade entre o quadro 12 e o 13
            double atraso = 0;
            if (!gera) pos = double(novo);
            else
            {
                double porSaida = mult ? 1.0 / mult : passo / periodo;
                atraso = periodo * (1.0 - porSaida) + passo * 0.75;
                double conteudo = Agora() - atraso;
                pos = double(novo);
                if (conteudo < hist[novo % HISTORICO].instante)
                {
                    pos = double(velho);
                    for (uint64_t n = novo; n > velho; n--)
                    {
                        double t0 = hist[(n - 1) % HISTORICO].instante, t1 = hist[n % HISTORICO].instante;
                        if (conteudo >= t0) { pos = double(n - 1) + (conteudo - t0) / std::max(1e-6, t1 - t0); break; }
                    }
                }
                if (mult)
                {
                    // encaixa em 1/mult com histerese: perto da fronteira, avança exatamente um passo por vez
                    double p = pos * mult, ant = posAnterior * mult;
                    double q = std::floor(p + 0.5);
                    if (temPos && std::abs(p - (ant + 1)) < 0.7) q = std::round(ant) + 1;
                    pos = std::min(q / mult, double(novo));
                }
            }
            const bool parado = temPos && pos <= posAnterior + 1e-6;
            if (parado && !cursorMudou) return; // nada novo para mostrar neste intervalo
            if (parado) pos = posAnterior;
            cursorMudou = false;

            double base = std::floor(pos + 1e-6);
            float t = float(pos - base);
            if (t < 0.02f) t = 0;
            if (t > 0.98f) { t = 0; base += 1; }
            base = std::min(base, double(novo));
            bool gerado = t > 0 && uint64_t(base) < novo;

            interp.filtro = c.filtro;
            LerMedidas();
            Medida& md = medidas[iMedida];
            bool medir = gerado && !md.ativa && md.junto && md.ini && md.fim;
            if (medir) { ctx->Begin(md.junto.Get()); ctx->End(md.ini.Get()); }
            ID3D11RenderTargetView* onde = ampliada ? interp.Composta() : rtv.Get();
            const float nitidez = ampliada ? 0.0f : c.nitidez; // ampliada: a nitidez entra depois, no tamanho final
            const float preto[4] = { 0, 0, 0, 1 };
            const bool faixas = (imagem.right - imagem.left) < (moldura.right - moldura.left) || (imagem.bottom - imagem.top) < (moldura.bottom - moldura.top);
            if (faixas) ctx->ClearRenderTargetView(rtv.Get(), preto);
            if (gerado) interp.DesenharGerado(hist[uint64_t(base) % HISTORICO], hist[(uint64_t(base) + 1) % HISTORICO], t, c.modo, onde, nitidez);
            else interp.DesenharReal(hist[uint64_t(base) % HISTORICO], onde, nitidez);
            if (ampliada) interp.Ampliar(rtv.Get(), imagem, c.nitidez);
            PorCursor();
            if (c.contador) PorContador();
            if (medir) { ctx->End(md.fim.Get()); ctx->End(md.junto.Get()); md.ativa = true; iMedida = (iMedida + 1) % 4; }

            HRESULT hr = cadeia->Present(1, 0);
            temVez = false;
            if (m.simularPerda.exchange(false)) hr = DXGI_ERROR_DEVICE_REMOVED;
            if (GpuPerdida(hr)) { HRESULT r = dev->GetDeviceRemovedReason(); throw ErroHR{ FAILED(r) ? r : hr, L"GPU reiniciada" }; }
            Checar(hr, L"apresentação");

            // quantos passos foram pulados (a GPU não deu conta)
            uint32_t pulos = 0;
            if (temPos && gera)
            {
                double esperado = mult ? 1.0 / mult : passo / periodo;
                double saltos = (pos - posAnterior) / esperado;
                if (saltos > 1.6) pulos = uint32_t(saltos + 0.4) - 1;
            }
            posAnterior = pos; temPos = true;
            if (!parado) nSaida++; // redesenhar só o cursor não conta como quadro
            Mostrar(true);
            std::lock_guard<std::mutex> g(m.mStatus);
            if (!parado) (gerado ? m.status.gerados : m.status.reais)++;
            m.status.perdidos += pulos;
            m.status.atraso_ms = float((atraso + passo) * 1000.0);
            m.status.ms_gpu = msGpu;
        }

        void AtualizarStatus(const RLConfig& c)
        {
            double agora = Agora();
            if (janelaFps == 0) janelaFps = agora;
            double dt = agora - janelaFps;
            if (dt < 1.0) return;
            float base = float(nCap / dt), sai = float(nSaida / dt);
            nCap = nSaida = 0; janelaFps = agora;
            std::wstring msg = c.multiplicador == 1 ? L"Filtro ativo. Ctrl+Alt+F9 desliga." : L"Gerador ativo. Ctrl+Alt+F9 desliga.";
            if (base < 1) msg = L"Ativo: a imagem do jogo está parada.";
            else if (c.multiplicador != 1 && base > hz * 0.97)
                msg = L"O jogo já atinge a taxa do monitor: não há espaço para quadros novos. Limite o FPS do jogo à metade.";
            else if (c.multiplicador != 1 && base < 24) msg = L"FPS base muito baixo: a imagem terá falhas. O ideal é o jogo manter 30 FPS ou mais.";
            else if (msGpu > 1000.0 / hz * 0.6) msg = L"A GPU está sobrecarregada: use o modo Desempenho ou limite o FPS do jogo.";
            wchar_t fps[96];
            if (sai > base * 1.15f) swprintf_s(fps, L"Jogo %.0f  \u2192  Tela %.0f FPS", base, sai);
            else swprintf_s(fps, L"%.0f FPS (sem gerar)", sai);
            MontarContador(aGravar ? std::wstring(L"GRAVANDO...") : std::wstring(fps));
            if (Agora() < avisoAte) msg = aviso;
            { std::lock_guard<std::mutex> g(m.mStatus); m.status.fps_base = base; m.status.fps_saida = sai; }
            m.Mensagem(ATIVO, S_OK, msg);
        }

        void Rodar()
        {
            CriarDispositivo();
            CriarJanela();
            CriarSaida();
            CriarCaptura();
            DWORD tarefa = 0; mmcss = AvSetMmThreadCharacteristicsW(L"Games", &tarefa);
            SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST);
            double proxChecagem = 0;
            while (!m.Encerrando())
            {
                MSG msg;
                while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE))
                {
                    if (msg.message == WM_HOTKEY && msg.wParam == ID_ATALHO) { m.Mensagem(PARADO, S_OK, L"Desligado pelo atalho Ctrl+Alt+F9."); return; }
                    if (msg.message == WM_HOTKEY && msg.wParam == ID_GRAVAR) ComecarGravacao();
                    TranslateMessage(&msg); DispatchMessageW(&msg);
                }
                // primeiro espera a vez na fila (uma por atualização da tela), depois olha a captura: imagem mais nova
                // Cada vez esperada precisa de um quadro entregue; sem quadro novo, ela fica guardada para a próxima volta.
                if (temVez || !visivel) EsperarVblank();
                else temVez = WaitForSingleObject(vez, 100) == WAIT_OBJECT_0;
                RLConfig c; { std::lock_guard<std::mutex> g(m.mStatus); c = m.config; }
                double agora = Agora();
                if (agora >= proxChecagem)
                {
                    proxChecagem = agora + 0.05;
                    if (!IsWindow(alvo)) { m.Mensagem(PARADO, S_OK, L"O jogo foi fechado; o Roda Liso desligou sozinho."); return; }
                    bool ativo = !IsIconic(alvo) && IsWindowVisible(alvo);
                    if (ativo && !c.sempre_visivel)
                    {
                        HWND frente = GetForegroundWindow();
                        ativo = frente == alvo || (frente && GetAncestor(frente, GA_ROOTOWNER) == alvo);
                    }
                    if (ativo)
                    {
                        // tela cheia exclusiva: a sobreposição não aparece, então não adianta gastar GPU
                        QUERY_USER_NOTIFICATION_STATE q;
                        if (SUCCEEDED(SHQueryUserNotificationState(&q)) && q == QUNS_RUNNING_D3D_FULL_SCREEN)
                        {
                            m.Mensagem(ERRO, E_NOTIMPL, L"O jogo está em tela cheia exclusiva. Mude para \"Janela sem bordas\" nas opções de vídeo do jogo.");
                            return;
                        }
                    }
                    alvoAtivo = ativo && SincronizarJanela();
                }
                ReceberQuadros();
                if (!alvoAtivo)
                {
                    Mostrar(false);
                    nCap = nSaida = 0; janelaFps = 0; temPos = false;
                    { std::lock_guard<std::mutex> g(m.mStatus); m.status.fps_base = m.status.fps_saida = 0; }
                    m.Mensagem(AGUARDANDO, S_OK, L"Aguardando: volte para a janela do jogo.");
                    if (m.Encerrando(30)) return;
                    continue;
                }
                CuidarDoCursor();
                Apresentar(c);
                AtualizarStatus(c);
            }
        }
    };
};

// O motor é criado na primeira chamada e nunca destruído: encerrar threads durante a descarga da DLL
// (DllMain) pode travar o processo. Quem desliga é rl_parar().
static Motor& M() { static Motor* m = new Motor(); return *m; }

static RLConfig Normalizar(const RLConfig* c)
{
    RLConfig r = *c;
    r.tela_cheia = r.tela_cheia != 0; r.contador = r.contador != 0;
    r.multiplicador = std::clamp(r.multiplicador, 0, 4);
    r.modo = std::clamp(r.modo, 0, 2);
    r.filtro = std::clamp(r.filtro, 0, 2);
    r.nitidez = std::isfinite(r.nitidez) ? std::clamp(r.nitidez, 0.0f, 1.0f) : 0.0f;
    return r;
}

// ------------------------------------------------------------------ API
RL_API int32_t rl_versao() { return 4; }

// Onde salvar as gravações de diagnóstico (Ctrl+Alt+G)
RL_API void rl_pasta_gravacao(const wchar_t* pasta)
{
    std::lock_guard<std::mutex> g(mPasta);
    pastaGravacao = pasta ? pasta : L"";
}

// Taxa de atualização do monitor onde a janela está (usada para escolher o limite de FPS do jogo)
RL_API int32_t rl_hz_da_janela(HWND janela)
{
    MONITORINFOEXW mi{}; mi.cbSize = sizeof mi;
    DEVMODEW dm{}; dm.dmSize = sizeof dm;
    if (GetMonitorInfoW(MonitorFromWindow(janela, MONITOR_DEFAULTTOPRIMARY), &mi)
        && EnumDisplaySettingsW(mi.szDevice, ENUM_CURRENT_SETTINGS, &dm) && dm.dmDisplayFrequency > 1)
        return int32_t(dm.dmDisplayFrequency);
    return 60;
}

RL_API int32_t rl_validar_janela(HWND h, wchar_t* motivo, int32_t n)
{
    std::wstring s; bool ok = ValidarJanela(h, s);
    if (motivo && n > 0) wcsncpy_s(motivo, size_t(n), s.c_str(), _TRUNCATE);
    return ok ? 1 : 0;
}

RL_API int32_t rl_iniciar(HWND h, const RLConfig* c)
{
    if (!c || c->tamanho != sizeof(RLConfig)) return 0;
    try { return M().Iniciar(h, Normalizar(c)); } catch (...) { return 0; }
}

RL_API int32_t rl_configurar(const RLConfig* c)
{
    if (!c || c->tamanho != sizeof(RLConfig)) return 0;
    M().Configurar(Normalizar(c));
    return 1;
}

RL_API void rl_parar() { try { M().Parar(); } catch (...) {} }

RL_API int32_t rl_status(RLStatus* s)
{
    if (!s || s->tamanho != sizeof(RLStatus)) return 0;
    *s = M().Status();
    return 1;
}

RL_API void rl_simular_perda_gpu() { M().SimularPerda(); }

// Interpola duas imagens BGRA (4 bytes por pixel, sem folga entre linhas). Usada nos testes de qualidade:
// não abre janela. software = 1 usa o renderizador por CPU do Windows (funciona sem placa de vídeo).
RL_API int32_t rl_interpolar_imagens(const uint8_t* ant, const uint8_t* atu, int32_t l, int32_t a,
                                     float t, int32_t modo, float nitidez, int32_t software, uint8_t* destino)
{
    if (!ant || !atu || !destino || l < 64 || a < 64 || l > 8192 || a > 8192) return E_INVALIDARG;
    try
    {
        ComPtr<ID3D11Device> dev; ComPtr<ID3D11DeviceContext> ctx;
        const D3D_FEATURE_LEVEL fl[] = { D3D_FEATURE_LEVEL_11_0 };
        Checar(D3D11CreateDevice(nullptr, software ? D3D_DRIVER_TYPE_WARP : D3D_DRIVER_TYPE_HARDWARE, nullptr,
            D3D11_CREATE_DEVICE_BGRA_SUPPORT, fl, 1, D3D11_SDK_VERSION, &dev, nullptr, &ctx), L"dispositivo");
        Interpolador ip; ip.Iniciar(dev.Get(), ctx.Get()); ip.Redimensionar(UINT(l), UINT(a));
        Quadro q0 = ip.CriarQuadro(), q1 = ip.CriarQuadro();
        ctx->UpdateSubresource(q0.cor.tex.Get(), 0, nullptr, ant, UINT(l) * 4, 0);
        ctx->UpdateSubresource(q1.cor.tex.Get(), 0, nullptr, atu, UINT(l) * 4, 0);
        D3D11_TEXTURE2D_DESC d{}; d.Width = UINT(l); d.Height = UINT(a); d.MipLevels = d.ArraySize = 1;
        d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1; d.BindFlags = D3D11_BIND_RENDER_TARGET;
        ComPtr<ID3D11Texture2D> alvo, leitura; ComPtr<ID3D11RenderTargetView> rtv;
        Checar(dev->CreateTexture2D(&d, nullptr, &alvo), L"textura");
        Checar(dev->CreateRenderTargetView(alvo.Get(), nullptr, &rtv), L"textura");
        d.BindFlags = 0; d.Usage = D3D11_USAGE_STAGING; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        Checar(dev->CreateTexture2D(&d, nullptr, &leitura), L"textura");
        ip.DesenharGerado(q0, q1, std::clamp(t, 0.0f, 1.0f), std::clamp(modo, 0, 2), rtv.Get(), nitidez);
        ctx->CopyResource(leitura.Get(), alvo.Get());
        D3D11_MAPPED_SUBRESOURCE mp; Checar(ctx->Map(leitura.Get(), 0, D3D11_MAP_READ, 0, &mp), L"leitura");
        for (int y = 0; y < a; y++) memcpy(destino + size_t(y) * l * 4, static_cast<uint8_t*>(mp.pData) + size_t(y) * mp.RowPitch, size_t(l) * 4);
        ctx->Unmap(leitura.Get(), 0);
        return S_OK;
    }
    catch (const ErroHR& e) { return e.hr; }
    catch (...) { return E_FAIL; }
}

// Só a ampliação/nitidez, sem gerar quadro: imagem BGRA de l x a para dl x da. Usada nos testes de qualidade.
RL_API int32_t rl_ampliar_imagem(const uint8_t* img, int32_t l, int32_t a, int32_t dl, int32_t da, int32_t filtro,
                                 float nitidez, int32_t software, uint8_t* destino)
{
    if (!img || !destino || l < 64 || a < 64 || dl < 64 || da < 64 || l > 8192 || a > 8192 || dl > 8192 || da > 8192)
        return E_INVALIDARG;
    try
    {
        ComPtr<ID3D11Device> dev; ComPtr<ID3D11DeviceContext> ctx;
        const D3D_FEATURE_LEVEL fl[] = { D3D_FEATURE_LEVEL_11_0 };
        Checar(D3D11CreateDevice(nullptr, software ? D3D_DRIVER_TYPE_WARP : D3D_DRIVER_TYPE_HARDWARE, nullptr,
            D3D11_CREATE_DEVICE_BGRA_SUPPORT, fl, 1, D3D11_SDK_VERSION, &dev, nullptr, &ctx), L"dispositivo");
        Interpolador ip; ip.Iniciar(dev.Get(), ctx.Get()); ip.Redimensionar(UINT(l), UINT(a));
        ip.filtro = std::clamp(filtro, 0, 2);
        Quadro q = ip.CriarQuadro();
        ctx->UpdateSubresource(q.cor.tex.Get(), 0, nullptr, img, UINT(l) * 4, 0);
        D3D11_TEXTURE2D_DESC d{}; d.Width = UINT(dl); d.Height = UINT(da); d.MipLevels = d.ArraySize = 1;
        d.Format = DXGI_FORMAT_B8G8R8A8_UNORM; d.SampleDesc.Count = 1; d.BindFlags = D3D11_BIND_RENDER_TARGET;
        ComPtr<ID3D11Texture2D> alvo, leitura; ComPtr<ID3D11RenderTargetView> rtv;
        Checar(dev->CreateTexture2D(&d, nullptr, &alvo), L"textura");
        Checar(dev->CreateRenderTargetView(alvo.Get(), nullptr, &rtv), L"textura");
        d.BindFlags = 0; d.Usage = D3D11_USAGE_STAGING; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        Checar(dev->CreateTexture2D(&d, nullptr, &leitura), L"textura");
        const float n = std::isfinite(nitidez) ? std::clamp(nitidez, 0.0f, 1.0f) : 0.0f;
        if (dl == l && da == a) ip.DesenharReal(q, rtv.Get(), n); // mesmo caminho do gerador em cada caso
        else
        {
            ip.DesenharReal(q, ip.Composta(), 0);
            ip.Ampliar(rtv.Get(), RECT{ 0, 0, dl, da }, n);
        }
        ctx->CopyResource(leitura.Get(), alvo.Get());
        D3D11_MAPPED_SUBRESOURCE mp; Checar(ctx->Map(leitura.Get(), 0, D3D11_MAP_READ, 0, &mp), L"leitura");
        for (int y = 0; y < da; y++) memcpy(destino + size_t(y) * dl * 4, static_cast<uint8_t*>(mp.pData) + size_t(y) * mp.RowPitch, size_t(dl) * 4);
        ctx->Unmap(leitura.Get(), 0);
        return S_OK;
    }
    catch (const ErroHR& e) { return e.hr; }
    catch (...) { return E_FAIL; }
}
