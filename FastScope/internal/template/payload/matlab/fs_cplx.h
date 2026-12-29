#ifndef FS_CPLX_H
#define FS_CPLX_H
/* Simulink simulation SDK complex containers, explicitly real/imag pairs.
 * This does not use MATLAB mxArray complex memory representation. */
static int fs_cplx_values(DTypeId id,const void *u,real_T *dst,size_t width)
{
    size_t k;
    if(!u||!dst)return 0;
    if(id==SS_DOUBLE){
        const creal_T *z=(const creal_T*)u;
        for(k=0;k<width;k++){dst[2*k]=z[k].re;dst[2*k+1]=z[k].im;}
    }else if(id==SS_SINGLE){
        const creal32_T *z=(const creal32_T*)u;
        for(k=0;k<width;k++){dst[2*k]=(real_T)z[k].re;dst[2*k+1]=(real_T)z[k].im;}
    }else return 0;
    return 1;
}
#endif
