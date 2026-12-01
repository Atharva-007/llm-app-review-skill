from fastapi import FastAPI, UploadFile

from app.defects import analyse_slab
from app.storage import store_original

app = FastAPI()


@app.post("/slabs/{customer_id}/photo")
async def upload(customer_id: str, file: UploadFile):
    data = await file.read()
    store_original(customer_id, file.filename, data)  # kept in S3, no expiry
    return analyse_slab(data, customer_id)
