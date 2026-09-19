from fastapi import FastAPI

app = FastAPI()


@app.get("/health")
def getHealthCheck():
    return {"status":200,"message":"Running"}