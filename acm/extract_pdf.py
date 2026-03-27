import sys
try:
    import PyPDF2
    pdf = PyPDF2.PdfReader('NSH_PS.pdf')
    print("PDF Loaded. Pages:", len(pdf.pages))
    for i, page in enumerate(pdf.pages[:5]):
        print(f"\n{'='*80}\nPAGE {i+1}\n{'='*80}")
        text = page.extract_text()
        print(text[:3000])
except ImportError:
    print("PyPDF2 not installed")
except Exception as e:
    print(f"Error: {e}")
