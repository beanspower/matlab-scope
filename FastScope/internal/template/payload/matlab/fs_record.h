#ifndef FS_RECORD_H
#define FS_RECORD_H
/* A stream accepts native Simulink scalar types and writes binary64 records.
 * Caller supplies real_T, real32_T, int*_T, uint*_T, boolean_T, and SS_* IDs
 * from Simulink (standalone tests supply equivalent typedefs, not a MEX ABI). */
#include <stdio.h>
#include <string.h>
typedef struct {
    FILE *f;
    real_T *buf;
    size_t cols, capacity, used;
    int have_last;
    real_T last;
    double last_flush;
} Group;
enum { FS_OK,FS_BACKWARD,FS_TYPE,FS_WRITE };
static int drain(Group *g)
{
    if(!g->used) return 1;
    if(fwrite(g->buf,sizeof(real_T)*g->cols,g->used,g->f)!=g->used || fflush(g->f)) return 0;
    g->used=0; return 1;
}
static int fs_push(Group *g,const void *u,int type,real_T t,double now)
{
    real_T *dst;int first;
    if(g->have_last && t<g->last)return FS_BACKWARD;
    first=!g->have_last;
    dst=g->buf+g->used*g->cols;dst[0]=t;
#define COPY_TYPE(ID,T) case ID: {size_t k;const T *v=(const T*)u;for(k=1;k<g->cols;k++)dst[k]=(real_T)v[k-1];break;}
    switch(type){
        case SS_DOUBLE: memcpy(dst+1,u,(g->cols-1)*sizeof(real_T));break;
        COPY_TYPE(SS_SINGLE,real32_T)
        COPY_TYPE(SS_INT8,int8_T)   COPY_TYPE(SS_UINT8,uint8_T)
        COPY_TYPE(SS_INT16,int16_T) COPY_TYPE(SS_UINT16,uint16_T)
        COPY_TYPE(SS_INT32,int32_T) COPY_TYPE(SS_UINT32,uint32_T)
        COPY_TYPE(SS_BOOLEAN,boolean_T)
        default:return FS_TYPE;
    }
#undef COPY_TYPE
    g->last=t;g->have_last=1;g->used++;
    if(first||g->used==g->capacity||now-g->last_flush>=0.10||now<g->last_flush){
        if(!drain(g))return FS_WRITE;
        g->last_flush=now;
    }
    return FS_OK;
}
#endif
