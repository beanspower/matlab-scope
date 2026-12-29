#ifndef FS_FXP_H
#define FS_FXP_H
/* SDK-backed native conversion. Never reinterpret a fixed-point stored integer
 * as a real-world value. Built-in numeric fast paths remain independent. */
#include "fixedpoint.h"
static int fs_fxp_kind(SimStruct *S,DTypeId id)
{
    int_T bits,n;
    if(id<0||!ssGetDataTypeIsFxpFltApiCompat(S,id))return 0;
    n=ssGetDataTypeSize(S,id);
    if(ssGetDataTypeStorageContainCat(S,id)==FXP_STORAGE_SCALEDDOUBLE)
        return n==(int_T)sizeof(real_T)?3:0;
    if(!ssGetDataTypeIsFixedPoint(S,id))return 0;
    bits=ssGetDataTypeFxpWordLength(S,id);
    if(bits<1||bits>128||n<1||n>16)return 0;
    if(bits>32)return 4;
    return bits==1&&!ssGetDataTypeFxpIsSigned(S,id)&&
           ssGetDataTypeIsScalingTrivial(S,id)?2:1;
}
static int fs_fxp_values(SimStruct *S,DTypeId id,size_t stride,
                         const void *u,real_T *dst,size_t width)
{
    size_t k;
    const unsigned char *raw=(const unsigned char*)u;
    if(!stride||stride>16||!u||!dst)return 0;
    for(k=0;k<width;k++){
        dst[k]=ssFxpConvertToRealWorldValue(S,raw+k*stride,stride,id);
        if(ssGetErrorStatus(S))return 0;
    }
    return 1;
}
#endif
