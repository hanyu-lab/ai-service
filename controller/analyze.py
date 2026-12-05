from fastapi import APIRouter
from service.schemas import AnalyzeRequest,AnalysisResult
from service import analyzer

routeranalyze=APIRouter()

@routeranalyze.post("/analyze",response_model=AnalysisResult)
def analyze_api(req: AnalyzeRequest):
        return analyzer.analyze(req.code)
   

