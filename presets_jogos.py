"""Roda Liso - Tabela dos presets gráficos (6 níveis por jogo).

Aqui NÃO existe nenhum arquivo de jogo: só o nome de cada opção e o valor que o Roda Liso usa em cada nível,
definidos pelo projeto. Quem tem o arquivo é o usuário; presets_motor.py altera apenas estas opções no arquivo
dele, preservando o resto (resolução, idioma, teclas, DLCs, placa de vídeo...).

Cada opção tem 6 valores, do Nível 1 (máximo de FPS) ao Nível 6. A chave é (seção, nome).
"""
import os

NIVEIS = (
    "Nível 1 - Mais Baixo (Máx. FPS)",
    "Nível 2 - Baixo",
    "Nível 3 - Normal",
    "Nível 4 - Alto",
    "Nível 5 - Muito Alto",
    "Nível 6 - Ultra (Empurrãozinho)",
)


def _igual(valor):
    return (valor,) * 6


_V, _F = "true", "false"

# ------------------------------------------------------------------ The Witcher 3 (versão clássica, DirectX 11)
_W3 = {
    ("Viewport", "VSync"): _igual(_F),
    ("Budget", "TerrainTileMipDataBudget"): ("20", "50", "50", "60", "60", "80"),
    ("Foliage", "MaxVisibilityDepth"): ("2", "3", "4", "5", "6", "7"),
    ("Gameplay/EntityPool", "SpawnedLimit"): ("25", "25", "45", "50", "75", "75"),
    ("LevelOfDetail", "DecalsHideDistance"): ("4", "8", "8", "9", "9", "13"),
    ("LevelOfDetail", "DimmerHideDistance"): ("15", "40", "40", "40", "40", "50"),
    ("LevelOfDetail", "DynamicDecalsHideDistance"): ("4", "12", "12", "14", "14", "18"),
    ("LevelOfDetail", "StripeHideDistance"): ("15", "40", "40", "40", "40", "50"),
    ("LevelOfDetail", "SwarmHideDistance"): ("60", "100", "100", "120", "120", "170"),
    ("PostProcess", "AllowAntialias"): (_F, _F, _F, _F, _V, _V),
    ("PostProcess", "AllowShafts"): _igual(_F),
    ("PostProcess", "AllowVignette"): _igual(_F),
    ("Rendering", "CascadeShadowDistanceScale0"): ("0", "0", "0.7", "0.7", "1", "1"),
    ("Rendering", "CascadeShadowDistanceScale1"): ("0", "0", "1", "1", "1", "1"),
    ("Rendering", "CascadeShadowDistanceScale2"): ("0", "1", "1", "1", "1", "1"),
    ("Rendering", "CascadeShadowDistanceScale3"): ("0", "0", "1", "1", "1", "1"),
    ("Rendering", "CascadeShadowFadeTreshold"): ("0.1", "0.1", "0.7", "1", "1.5", "1.5"),
    ("Rendering", "DecalsChance"): ("0", "1", "1", "1", "1", "1"),
    ("Rendering", "GlobalOceanTesselationFactor"): ("0", "0", "0", "1", "1", "4"),
    ("Rendering", "GrassDensity"): ("200", "600", "1200", "1400", "1400", "1800"),
    ("Rendering", "HairWorksGlobalDensityQuality"): _igual("0"),
    ("Rendering", "HairWorksGlobalDetailLODFactor"): _igual("0"),
    ("Rendering", "HairWorksGlobalStrandSmoothness"): _igual("0"),
    ("Rendering", "HairWorksGlobalWidthLimit"): _igual("0"),
    ("Rendering", "HairWorkstGlobalDensityLimit"): _igual("0"),
    ("Rendering", "MaxCascadeCount"): ("0", "1", "1", "1", "2", "2"),
    ("Rendering", "MaxCubeShadowSize"): ("0", "0", "128", "128", "256", "256"),
    ("Rendering", "MaxSpotShadowSize"): ("1", "1", "128", "128", "256", "256"),
    ("Rendering", "MaxTerrainShadowAtlasCount"): ("1", "1", "1", "1", "1", "2"),
    ("Rendering", "MaxTextureAnizotropy"): ("4", "4", "8", "8", "16", "16"),
    # nos arquivos antigos os níveis 4 e 5 tinham 0 (pior que o nível 2)
    ("Rendering", "MeshLODDistanceScale"): ("0", "1", "1", "1", "1", "1"),
    ("Rendering", "MeshRenderingDistanceScale"): ("0", "0", "0", "0", "0", "1"),
    ("Rendering", "TerrainReadAheadDistance"): ("80", "150", "160", "170", "170", "190"),
    ("Rendering", "TextureMemoryBudget"): ("156", "256", "420", "440", "440", "480"),
    ("Rendering", "TextureStreamingDistanceLimitSq"): ("6000", "18000", "18000", "20000", "20000", "30000"),
    ("Rendering/SpeedTree", "FoliageDistanceScale"): ("0.1", "0.4", "0.4", "0.5", "0.5", "0.7"),
    ("Rendering/SpeedTree", "FoliageShadowDistanceScale"): ("0", "0", "0", "2", "2", "4"),
    ("Rendering/SpeedTree", "GrassDistanceScale"): ("0.1", "0.2", "0.2", "0.3", "0.3", "0.4"),
    ("Rendering/SpeedTree", "GrassGenerationEfficiency"): ("0", "0", "0", "0", "0", "0.075"),
    ("Rendering/SpeedTree", "GrassRingSize"): ("0", "0", "0", "0", "0", "1194304"),
}

# ------------------------------------------------------------------ The Witcher 3 (Next-Gen, DirectX 12)
# Nesta versão os valores são relativos: do piso (nível 1) em direção ao que o PRÓPRIO usuário usava.
# O nível nunca fica mais pesado que a configuração original dele. Formato: chave -> (piso, tipo).
#   tipo: "num" decimal | "int" inteiro | "pot2" potência de 2 | "bool"
_W3_DX12_PISO = {
    ("Gameplay/EntityPool", "SpawnedLimit"): ("15", "int"),
    ("LevelOfDetail", "SwarmHideDistance"): ("50", "int"),
    ("LevelOfDetail", "DecalsHideDistance"): ("10", "int"),
    ("LevelOfDetail", "DimmerHideDistance"): ("30", "int"),
    ("LevelOfDetail", "DynamicDecalsHideDistance"): ("10", "int"),
    ("LevelOfDetail", "StripeHideDistance"): ("40", "int"),
    ("PostProcess", "SSAOEnabled"): ("0", "int"),
    ("Rendering", "SSREnabled"): (_F, "bool"),
    ("Rendering", "GrassDensity"): ("200", "int"),
    ("Rendering", "DecalsSpawnDistanceCutoff"): ("5", "int"),
    ("Rendering", "GlobalOceanTesselationFactor"): ("8", "pot2"),
    ("Rendering", "MaxTextureAnizotropy"): ("1", "pot2"),
    ("Rendering", "MaxCascadeCount"): ("2", "int"),
    ("Rendering", "CascadeShadowDistanceScale3"): ("0.5", "num"),
    ("Rendering", "MeshLODDistanceScale"): ("0.8", "num"),
    ("Rendering", "MeshRenderingDistanceScale"): ("1", "num"),
    ("Rendering", "MaxSpotShadowSize"): ("256", "pot2"),
    ("Rendering", "MaxCubeShadowSize"): ("256", "pot2"),
    ("Rendering", "TerrainReadAheadDistance"): ("100", "int"),
    ("Rendering/SpeedTree", "GrassDistanceScale"): ("0.7", "num"),
    ("Rendering/SpeedTree", "FoliageShadowDistanceScale"): ("8", "num"),
    ("Rendering/SpeedTree", "GrassRingSize"): ("1048576", "pot2"),
    ("Rendering/RT", "EnableRT"): (_F, "bool"),
    ("Rendering/RT", "RTAOEnabled"): (_F, "bool"),
    ("Rendering/RT", "Shadows"): (_F, "bool"),
    ("Foliage", "MaxVisibilityDepth"): ("3", "int"),
}

# ------------------------------------------------------------------ GTA V (Legacy)
_GTAV = {
    ("graphics", "Tessellation"): _igual("0"),
    ("graphics", "LodScale"): _igual("0.000000"),
    ("graphics", "MaxLodScale"): ("-0.250000", "-0.250000", "0.000000", "0.000000", "0.000000", "0.000000"),
    ("graphics", "PedLodBias"): ("0.000000", "0.000000", "0.200000", "0.200000", "0.200000", "0.200000"),
    ("graphics", "ShadowQuality"): ("0", "0", "1", "1", "2", "2"),
    # 0 = nítida (mais leve) ... 3 = mais suave (mais pesada). Nos arquivos antigos a ordem estava invertida.
    ("graphics", "Shadow_SoftShadows"): ("0", "0", "1", "1", "1", "1"),
    ("graphics", "Shadow_Distance"): ("0.000000", "0.000000", "0.750000", "0.750000", "1.000000", "1.000000"),
    ("graphics", "Shadow_SplitZStart"): ("0.000000", "0.000000", "0.700000", "0.700000", "0.930000", "0.930000"),
    ("graphics", "Shadow_SplitZEnd"): ("0.000000", "0.000000", "0.600000", "0.600000", "0.890000", "0.890000"),
    ("graphics", "Shadow_aircraftExpWeight"): ("0.000000", "0.000000", "0.000000", "0.000000", "0.990000", "0.990000"),
    ("graphics", "ReflectionQuality"): _igual("0"),
    ("graphics", "ReflectionMSAA"): _igual("0"),
    ("graphics", "Reflection_MipBlur"): (_F, _F, _F, _F, _V, _V),
    ("graphics", "SSAO"): _igual("0"),
    ("graphics", "AnisotropicFiltering"): ("0", "0", "8", "8", "16", "16"),
    ("graphics", "MSAA"): _igual("0"),
    ("graphics", "SamplingMode"): ("1", "2", "2", "3", "3", "4"),  # escala de resolução interna
    ("graphics", "TextureQuality"): ("0", "0", "1", "1", "1", "1"),
    ("graphics", "ParticleQuality"): _igual("0"),
    ("graphics", "WaterQuality"): _igual("0"),
    ("graphics", "ShaderQuality"): _igual("0"),
    ("graphics", "Shader_SSA"): _igual(_F),
    ("graphics", "Lighting_FogVolumes"): (_F, _F, _F, _F, _V, _V),
    ("graphics", "DX_Version"): _igual("1"),
    ("graphics", "CityDensity"): ("0.000000", "0.000000", "0.200000", "0.200000", "0.500000", "0.500000"),
    ("graphics", "PedVarietyMultiplier"): ("0.000000", "0.000000", "0.200000", "0.200000", "0.500000", "0.500000"),
    ("graphics", "VehicleVarietyMultiplier"): ("0.000000", "0.000000", "0.200000", "0.200000", "0.500000", "0.500000"),
    ("graphics", "PostFX"): _igual("0"),
    ("graphics", "DoF"): _igual(_F),
    ("video", "VSync"): _igual("0"),
}

# ------------------------------------------------------------------ Resident Evil 3 (2020)
_RE3 = {
    ("RenderConfig", "PCImage_Quality"): ("0", "1", "1", "2", "2", "3"),
    ("RenderConfig", "PCRenderingMethod"): ("1", "1", "0", "0", "0", "0"),
    ("RenderConfig", "PCTextureQuality"): ("0", "0", "2", "2", "5", "5"),
    ("RenderConfig", "PCSamplerQuality"): ("0", "0", "3", "3", "4", "4"),
    ("RenderConfig", "PCShadowQuality"): ("0", "0", "1", "1", "2", "2"),
    ("RenderConfig", "PCFidelityFXResolution"): ("4", "4", "4", "3", "3", "2"),
    ("RenderConfig", "PCMeshQuality"): _igual("0"),
    ("RenderConfig", "PCShadowCacheEnable"): _igual("0"),
    ("RenderConfig", "PCAOSetting"): _igual("0"),
    ("RenderConfig", "PCVolumeLight"): _igual("0"),
    ("RenderConfig", "PCGIReflection"): _igual("0"),
    ("RenderConfig", "PCRaytracingReflection"): _igual("0"),
    ("RenderConfig", "PCRaytracingAO"): _igual("0"),
}

# ------------------------------------------------------------------ Assassin's Creed IV Black Flag
# Faixas aceitas pelo jogo (gravadas por ele em GFXSettings.AC4BFSP.xml): ambiente 0-4, texturas 0-2,
# sombras 0-6, reflexos 0-2, raios de luz 0-2, SSAO 0-3, partículas APEX 0-3.
_AC4 = {
    ("Graphics_DX11", "EnvironmentQuality"): ("0", "1", "1", "2", "3", "3"),
    ("Graphics_DX11", "TextureQuality"): ("0", "0", "1", "1", "2", "2"),
    ("Graphics_DX11", "ShadowQuality"): ("0", "0", "1", "1", "2", "3"),
    ("Graphics_DX11", "ReflectionQuality"): ("0", "0", "0", "1", "1", "2"),
    ("Graphics_DX11", "GodRays"): ("0", "0", "0", "1", "1", "2"),
    ("Graphics_DX11", "SSAO"): ("0", "0", "0", "1", "1", "2"),
    ("Graphics_DX11", "AntiAliasingMode"): ("0", "0", "0", "1", "1", "1"),
    ("Graphics_DX11", "UseVolumetricFog"): ("0", "0", "0", "0", "1", "1"),
    ("Graphics_DX11", "MotionBlur"): _igual("0"),
    ("Graphics_DX11", "ApexParticles"): _igual("0"),
    ("Graphics_DX11", "VSync"): _igual("0"),
}

# ------------------------------------------------------------------ Cyberpunk 2077
# O próprio UserSettings.json lista os valores aceitos; o motor confere cada um antes de gravar.
_A, _RT = "/graphics/advanced", "/graphics/raytracing"
_B, _M, _H = "Low", "Medium", "High"
_CP77 = {
    ("/graphics/presets", "TextureQuality"): (_B, _B, _M, _M, _H, _H),
    (_RT, "RayTracing"): _igual(False),
    (_RT, "RayTracedReflections"): _igual(False),
    (_RT, "RayTracedSunShadows"): _igual(False),
    (_RT, "RayTracedLocalShadows"): _igual(False),
    (_RT, "RayTracedLighting"): _igual("Off"),
    (_RT, "RayTracedPathTracing"): _igual(False),
    (_A, "ContactShadows"): (False, False, False, True, True, True),
    (_A, "FacialTangentUpdates"): (False, False, False, False, True, True),
    (_A, "Anisotropy"): (1, 4, 4, 8, 8, 16),
    (_A, "ShadowMeshQuality"): (_B, _B, _B, _M, _M, _H),
    (_A, "LocalShadowsQuality"): ("Off", _B, _B, _M, _M, _H),
    (_A, "CascadedShadowsRange"): (_B, _B, _B, _M, _M, _H),
    (_A, "CascadedShadowsResolution"): (_B, _B, _B, _M, _M, _H),
    (_A, "DistantShadowsResolution"): (_B, _B, _B, _B, _H, _H),
    (_A, "VolumetricFogResolution"): (_B, _B, _B, _M, _M, _H),
    (_A, "VolumetricCloudsQuality"): ("Off", "Off", _M, _M, _H, _H),
    (_A, "MaxDynamicDecals"): (_B, _B, _M, _M, _H, _H),
    (_A, "ScreenSpaceReflectionsQuality"): ("Off", "Off", _B, _B, _M, _H),
    (_A, "SubsurfaceScatteringQuality"): (_B, _B, _B, _M, _M, _H),
    (_A, "AmbientOcclusion"): ("Off", "Off", _B, _B, _M, _M),
    (_A, "ColorPrecision"): (_M, _M, _M, _M, _M, _H),
    (_A, "MirrorQuality"): (_B, _B, _B, _M, _M, _H),
    (_A, "LODPreset"): (_B, _B, _M, _M, _H, _H),
    ("/graphics/performance", "CrowdDensity"): (_B, _B, _M, _M, _H, _H),
    ("/graphics/basic", "DepthOfField"): (False, False, False, True, True, True),
    ("/graphics/basic", "MotionBlur"): ("Off", "Off", "Off", "Off", _B, _B),
}

# ------------------------------------------------------------------ Cadastro
# local: "documentos" | "localappdata" | "steam" (pasta de instalação do jogo)
# adicionar: True = pode criar a opção se ela não existir no arquivo (o jogo a reconhece, mas só grava quando muda)
# limite_fps: chaves do limitador do próprio jogo, com uma função que devolve o valor para N FPS (0 = sem limite)
JOGOS = {
    "The Witcher 3 2015": {
        "processos": ("witcher3.exe",), "appids": (292030, 499450),
        "arquivos": (
            {"nome": "user.settings", "formato": "ini", "local": "documentos", "pasta": "The Witcher 3",
             "opcoes": _W3, "adicionar": True, "limite_fps": {("Engine", "LimitFPS"): str}},
            {"nome": "dx12user.settings", "formato": "ini", "local": "documentos", "pasta": "The Witcher 3",
             "relativo": _W3_DX12_PISO, "limite_fps": {("Engine", "LimitFPS"): str}},
        ),
        "nota": "Vale para a versão clássica (DX11) e para a Next-Gen (DX12).",
    },
    "GTA V": {
        "processos": ("gta5.exe",), "appids": (271590,),
        "arquivos": (
            {"nome": "settings.xml", "formato": "xml", "local": "documentos",
             "pasta": os.path.join("Rockstar Games", "GTA V"), "opcoes": _GTAV},
        ),
        "nota": "Para GTA V Legacy. A versão Enhanced usa outro arquivo e não é alterada.",
    },
    "Cyberpunk 2077": {
        "processos": ("cyberpunk2077.exe",), "appids": (1091500,),
        "arquivos": (
            {"nome": "UserSettings.json", "formato": "cp77", "local": "localappdata",
             "pasta": os.path.join("CD Projekt Red", "Cyberpunk 2077"), "opcoes": _CP77,
             "limite_fps": {("/video/display", "MaximumFPS_OnOff"): bool,
                            ("/video/display", "MaximumFPS_Value"): lambda n: n or None}},
        ),
        "nota": "Não muda resolução nem FSR/DLSS/XeSS: ajuste isso dentro do jogo.",
    },
    "Resident Evil 3 Remake": {
        "processos": ("re3.exe",), "appids": (952060,),
        "arquivos": (
            {"nome": "re3_config.ini", "formato": "ini", "local": "steam", "pasta": "", "opcoes": _RE3},
        ),
        "nota": "O arquivo fica na pasta onde o jogo está instalado.",
    },
    "Assassin's Creed IV Black Flag": {
        "processos": ("ac4bfsp.exe",), "appids": (242050,),
        "arquivos": (
            {"nome": "Assassin4.ini", "formato": "ini", "local": "documentos",
             "pasta": "Assassin's Creed IV Black Flag", "opcoes": _AC4},
        ),
        "nota": "",
    },
}
