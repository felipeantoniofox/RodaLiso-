// Roda Liso - "jogo" de teste para o gerador de quadros.
// Janela sem bordas (ou com título) desenhada em Direct3D 11 com FPS travado: uma cena que se move para o
// lado, objetos em outra velocidade e um HUD parado. Serve para testar e para demonstrar sem usar nenhum jogo.
//
// Uso: janela_teste.exe [fps=30] [largura=1280] [altura=720] [segundos=0 (sem limite)] [titulo=0|1] [carga=0]
// carga > 0 simula um jogo pesado: cada pixel gasta esse número de contas. fps 0 = sem limite, como um jogo destravado.
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_3.h>
#include <d3dcompiler.h>
#include <wrl/client.h>
#include <cstdlib>
#include <cstring>
#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "d3dcompiler.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "winmm.lib")
#include <timeapi.h>
#include <shellapi.h>
using Microsoft::WRL::ComPtr;

static const char* HLSL = R"(
cbuffer C : register(b0) { float2 tam; float tempo; float carga; };
float4 VS(uint id : SV_VertexID) : SV_Position { float2 uv = float2((id << 1) & 2, id & 2); return float4(uv * float2(2,-2) + float2(-1,1), 0, 1); }
float h(float2 p) { return frac(sin(dot(p, float2(127.1, 311.7))) * 43758.5453); }
float ruido(float2 p) { float2 i = floor(p), f = frac(p); f = f*f*(3-2*f);
  return lerp(lerp(h(i), h(i+float2(1,0)), f.x), lerp(h(i+float2(0,1)), h(i+1), f.x), f.y); }
float4 PS(float4 pos : SV_Position) : SV_Target {
  float2 p = pos.xy;
  float peso = 0; [loop] for (int i = 0; i < (int)carga; i++) peso += sin(p.x * 0.001 + i) * 0.000001;
  if (p.x < 220 && p.y < 60) { // HUD parado
    float b = p.x > 12 && p.x < 12 + 190 && p.y > 20 && p.y < 40 ? 1 : 0;
    return float4(lerp(float3(0.05,0.05,0.08), float3(0.2,0.8,0.3), b), 1); }
  float2 m = p + float2(tempo * 260, 0);               // fundo: 260 px/s
  float3 c = lerp(float3(0.12,0.2,0.35), float3(0.5,0.55,0.4), ruido(m / 60) * 0.6 + ruido(m / 14) * 0.4);
  float2 g = frac(m / float2(160, 120)); if (g.x < 0.03 || g.y < 0.04) c *= 0.5;
  float2 centro = float2(tam.x * (0.5 + 0.3 * sin(tempo * 1.3)), tam.y * 0.55); // personagem
  float2 d = abs(p - centro); if (d.x < 40 && d.y < 70) c = float3(0.85, 0.35 + 0.3 * step(0.5, frac((p.y - centro.y) / 20)), 0.2);
  return float4(c + peso * 0.0001, 1); }
)";

static LRESULT CALLBACK Proc(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_DESTROY || (m == WM_KEYDOWN && w == VK_ESCAPE)) { PostQuitMessage(0); return 0; }
    return DefWindowProcW(h, m, w, l);
}

int WINAPI wWinMain(HINSTANCE hi, HINSTANCE, PWSTR, int)
{
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    int n = 0; LPWSTR* av = CommandLineToArgvW(GetCommandLineW(), &n);
    auto arg = [&](int i, int padrao) { return n > i ? _wtoi(av[i]) : padrao; };
    int fps = arg(1, 30), l = arg(2, 1280), a = arg(3, 720), seg = arg(4, 0), titulo = arg(5, 0), carga = arg(6, 0);
    if (fps < 0 || l < 320 || a < 200) return 2;

    WNDCLASSW wc{}; wc.lpfnWndProc = Proc; wc.hInstance = hi; wc.lpszClassName = L"RodaLisoJanelaTeste"; wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    RegisterClassW(&wc);
    DWORD est = titulo ? WS_OVERLAPPEDWINDOW : WS_POPUP;
    RECT r{ 0, 0, l, a }; AdjustWindowRect(&r, est, FALSE);
    HWND h = CreateWindowExW(0, wc.lpszClassName, L"Roda Liso - Janela de Teste", est | WS_VISIBLE, 40, 40, r.right - r.left, r.bottom - r.top, nullptr, nullptr, hi, nullptr);
    if (!h) return 3;

    ComPtr<ID3D11Device> dev; ComPtr<ID3D11DeviceContext> ctx; ComPtr<IDXGISwapChain> sc;
    DXGI_SWAP_CHAIN_DESC sd{}; sd.BufferDesc.Width = UINT(l); sd.BufferDesc.Height = UINT(a); sd.BufferDesc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    sd.SampleDesc.Count = 1; sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT; sd.BufferCount = 2; sd.OutputWindow = h; sd.Windowed = TRUE; sd.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    if (FAILED(D3D11CreateDeviceAndSwapChain(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &sd, &sc, &dev, nullptr, &ctx))) return 4;
    ComPtr<ID3DBlob> v, p, e; ComPtr<ID3D11VertexShader> vs; ComPtr<ID3D11PixelShader> ps; ComPtr<ID3D11Buffer> cb;
    if (FAILED(D3DCompile(HLSL, strlen(HLSL), nullptr, nullptr, nullptr, "VS", "vs_5_0", 0, 0, &v, &e))) return 5;
    if (FAILED(D3DCompile(HLSL, strlen(HLSL), nullptr, nullptr, nullptr, "PS", "ps_5_0", 0, 0, &p, &e))) return 6;
    dev->CreateVertexShader(v->GetBufferPointer(), v->GetBufferSize(), nullptr, &vs);
    dev->CreatePixelShader(p->GetBufferPointer(), p->GetBufferSize(), nullptr, &ps);
    D3D11_BUFFER_DESC bd{ 16, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0 }; dev->CreateBuffer(&bd, nullptr, &cb);
    ComPtr<ID3D11Texture2D> bb; ComPtr<ID3D11RenderTargetView> rtv;
    sc->GetBuffer(0, IID_PPV_ARGS(&bb)); dev->CreateRenderTargetView(bb.Get(), nullptr, &rtv);

    // a tela é desenhada em faixas, com um comando por faixa: como um jogo, a placa pode intercalar outro trabalho
    const int FAIXAS = 64;
    ComPtr<ID3D11RasterizerState> corte; D3D11_RASTERIZER_DESC rd{}; rd.FillMode = D3D11_FILL_SOLID; rd.CullMode = D3D11_CULL_NONE; rd.ScissorEnable = TRUE;
    dev->CreateRasterizerState(&rd, &corte);

    timeBeginPeriod(1);
    LARGE_INTEGER f, t0, t; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t0);
    MSG m{};
    for (long long q = 0; m.message != WM_QUIT; q++)
    {
        while (PeekMessageW(&m, nullptr, 0, 0, PM_REMOVE)) { if (m.message == WM_QUIT) break; DispatchMessageW(&m); }
        double alvo = fps ? double(q) / fps : 0, agora = 0;
        for (;;) { QueryPerformanceCounter(&t); agora = double(t.QuadPart - t0.QuadPart) / double(f.QuadPart); if (agora >= alvo) break; if (alvo - agora > 0.002) Sleep(1); }
        if (seg && agora > seg) break;
        float c[4] = { float(l), float(a), float(fps ? alvo : agora), float(carga) };
        ctx->UpdateSubresource(cb.Get(), 0, nullptr, c, 0, 0);
        D3D11_VIEWPORT vp{ 0, 0, float(l), float(a), 0, 1 };
        ctx->OMSetRenderTargets(1, rtv.GetAddressOf(), nullptr); ctx->RSSetViewports(1, &vp);
        ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        ctx->VSSetShader(vs.Get(), nullptr, 0); ctx->PSSetShader(ps.Get(), nullptr, 0); ctx->PSSetConstantBuffers(0, 1, cb.GetAddressOf());
        ctx->RSSetState(corte.Get());
        for (int i = 0; i < FAIXAS; i++)
        {
            D3D11_RECT faixa{ 0, LONG(a) * i / FAIXAS, LONG(l), LONG(a) * (i + 1) / FAIXAS };
            ctx->RSSetScissorRects(1, &faixa);
            ctx->Draw(3, 0);
            if (carga) ctx->Flush();
        }
        if (FAILED(sc->Present(0, 0))) return 7;
    }
    timeEndPeriod(1);
    return 0;
}
