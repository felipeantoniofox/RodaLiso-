"""Os testes nunca tocam nos dados reais: pasta de dados e pasta Documentos são temporárias."""
import os
import sys
import tempfile

os.environ["RODALISO_DADOS"] = tempfile.mkdtemp(prefix="rodaliso_teste_")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
