#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#include "fs_fxp.h"
#include "fs_cplx.h"
int main(void){
    SimStruct s={0};double y[8];
    uint8_t gate[4]={0,1,1,0};int16_t signedValues[4]={-8,0,8,2047};
    uint32_t unsignedValues[4]={0,1,4294967295U,65536};
    int64_t wide[2]={-16,9007199254740992LL};
    uint64_t wide128[2][2]={{16,0},{32,1}};
    double scaledDouble[2]={-.125,7.25};
    creal_T z[2]={{1.5,-2.25},{3.25,4.5}};
    creal32_T w[2]={{.25f,-1.75f},{-4.f,2.25f}};
    assert(fs_fxp_kind(&s,9)==0&&fs_fxp_kind(&s,17)==0&&fs_fxp_kind(&s,18)==0);
    assert(fs_fxp_kind(&s,10)==2&&fs_fxp_kind(&s,11)==1&&fs_fxp_kind(&s,12)==1&&fs_fxp_kind(&s,14)==1);
    assert(fs_fxp_kind(&s,13)==4&&fs_fxp_kind(&s,16)==4&&fs_fxp_kind(&s,15)==3);
    assert(fs_fxp_values(&s,10,1,gate,y,4)&&y[0]==0&&y[1]==1&&y[2]==1&&y[3]==0);
    assert(fs_fxp_values(&s,11,1,gate,y,4)&&y[0]==2&&y[1]==2.25);
    assert(fs_fxp_values(&s,12,2,signedValues,y,4)&&y[0]==-1.5&&y[1]==-.5&&y[2]==.5&&y[3]==255.375);
    assert(fs_fxp_values(&s,14,4,unsignedValues,y,4)&&y[2]==4294967295.&&y[3]==65536.);
    assert(fs_fxp_values(&s,13,8,wide,y,2)&&y[0]==-1.&&y[1]==562949953421312.);
    assert(fs_fxp_values(&s,16,16,wide128,y,2)&&y[0]==1.&&y[1]==1152921504606846976.);
    assert(fs_fxp_values(&s,15,8,scaledDouble,y,2)&&y[0]==-.125&&y[1]==7.25);
    assert(!fs_fxp_values(&s,12,1,signedValues,y,4)&&s.error);
    assert(fs_cplx_values(SS_DOUBLE,z,y,2)&&y[0]==1.5&&y[1]==-2.25&&y[2]==3.25&&y[3]==4.5);
    assert(fs_cplx_values(SS_SINGLE,w,y,2)&&y[0]==.25&&y[1]==-1.75&&y[2]==-4.&&y[3]==2.25);
    assert(!fs_cplx_values(4,w,y,2));
    puts("PASS: fixed-point SDK dispatch, stride, signed/bias/uint32/64/128, DTO, complex pair order, rejection");
}
