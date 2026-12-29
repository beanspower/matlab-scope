/* FastScope: normal-mode Level-2 C MEX S-function, one stream per input. */
#define S_FUNCTION_NAME fastscope_capture
#define S_FUNCTION_LEVEL 2
#include "simstruc.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#ifdef _WIN32
#include <windows.h>
#include <wchar.h>
#else
#include <sys/time.h>
#endif
#define MAX_PORTS 128
enum { PORTS, NAMES, LIVE, NPARAM };
#include "fs_record.h"
#include "fs_fxp.h"
#include "fs_cplx.h"
typedef struct { Group *g; real_T **converted; size_t *stride; int_T n; mxArray *done; int broken; } Capture;
static double wallsec(void)
{
#ifdef _WIN32
    return 0.001*(double)GetTickCount();
#else
    struct timeval tv; gettimeofday(&tv,NULL); return (double)tv.tv_sec+1e-6*tv.tv_usec;
#endif
}
/* Keep Windows paths Unicode, including a non-ASCII user profile. */
static FILE *open_path(const mxArray *path,int append)
{
    FILE *f;
#ifdef _WIN32
    size_t n=mxGetNumberOfElements(path);
    wchar_t *w=(wchar_t*)calloc(n+1,sizeof(wchar_t));
    if(!w) return NULL;
    memcpy(w,mxGetChars(path),n*sizeof(mxChar));
    f=_wfopen(w,append?L"ab":L"wb"); free(w);
#else
    char *s=mxArrayToString(path); if(!s) return NULL;
    f=fopen(s,append?"ab":"wb"); mxFree(s);
#endif
    return f;
}
#define MDL_CHECK_PARAMETERS
static void mdlCheckParameters(SimStruct *S)
{
    const mxArray *p=ssGetSFcnParam(S,PORTS);
    if(!mxIsDouble(p)||mxIsComplex(p)||mxGetNumberOfElements(p)!=1||
       !(mxGetScalar(p)>=1 && mxGetScalar(p)<=MAX_PORTS) || mxGetScalar(p)!=floor(mxGetScalar(p))){
        ssSetErrorStatus(S,"FastScope: input port count must be an integer from 1 to 128.");
    }
}
static void mdlInitializeSizes(SimStruct *S)
{
    int_T p,n;
    ssSetNumSFcnParams(S,NPARAM);
    if(ssGetNumSFcnParams(S)!=ssGetSFcnParamsCount(S)) return;
    mdlCheckParameters(S); if(ssGetErrorStatus(S)) return;
    n=(int_T)mxGetScalar(ssGetSFcnParam(S,PORTS));
    for(p=0;p<NPARAM;p++){
        ssSetSFcnParamTunable(S,p,SS_PRM_NOT_TUNABLE);
    }
    ssSetNumContStates(S,0); ssSetNumDiscStates(S,0);
    ssFxpSetU32BitRegionCompliant(S,1);
    ssAllowSignalsWithMoreThan2D(S);
    if(!ssSetNumInputPorts(S,n)) return;
    for(p=0;p<n;p++){
        if(!ssSetInputPortDimensionInfo(S,p,DYNAMIC_DIMENSION))return;
        ssSetInputPortDataType(S,p,DYNAMICALLY_TYPED);
        ssSetInputPortComplexSignal(S,p,COMPLEX_INHERITED);
        ssSetInputPortDirectFeedThrough(S,p,1);
        /* Request contiguous signals across releases, including R2026a+. */
        ssSetInputPortRequiredContiguous(S,p,1);
        ssSetInputPortSampleTime(S,p,INHERITED_SAMPLE_TIME);
        ssSetInputPortOffsetTime(S,p,0.);
    }
    if(!ssSetNumOutputPorts(S,0)) return;
    ssSetNumSampleTimes(S,PORT_BASED_SAMPLE_TIMES);
    ssSetNumPWork(S,1);
    ssSetOptions(S,SS_OPTION_CALL_TERMINATE_ON_EXIT);
}
#define MDL_SET_INPUT_PORT_DIMENSION_INFO
static void mdlSetInputPortDimensionInfo(SimStruct *S,int_T port,const DimsInfo_T *d)
{
    if(d->width<1 || d->numDims<1){
        ssSetErrorStatus(S,"FastScope: signal dimensions must be fixed and nonempty.");return;
    }
    if(!ssSetInputPortDimensionInfo(S,port,d))return;
}
#define MDL_SET_DEFAULT_PORT_DIMENSION_INFO
static void mdlSetDefaultPortDimensionInfo(SimStruct *S)
{
    int_T p;
    for(p=0;p<ssGetNumInputPorts(S);p++)
        if(ssGetInputPortWidth(S,p)==DYNAMICALLY_SIZED)
            if(!ssSetInputPortVectorDimension(S,p,1))return;
}
static int supported_type(DTypeId id)
{
    return id==SS_DOUBLE||id==SS_SINGLE||id==SS_BOOLEAN||id==SS_INT8||id==SS_UINT8||
           id==SS_INT16||id==SS_UINT16||id==SS_INT32||id==SS_UINT32;
}
#define MDL_SET_INPUT_PORT_DATA_TYPE
static void mdlSetInputPortDataType(SimStruct *S,int_T p,DTypeId id)
{
    if(!supported_type(id)&&!fs_fxp_kind(S,id)){ssSetErrorStatus(S,"FastScope accepts real double/single, boolean, built-in 8/16/32-bit integers and real fixed-point 1-128 bit or scaled-double inputs; convert other types explicitly.");return;}
    ssSetInputPortDataType(S,p,id);
}
#define MDL_SET_DEFAULT_PORT_DATA_TYPES
static void mdlSetDefaultPortDataTypes(SimStruct *S)
{
    int_T p;
    for(p=0;p<ssGetNumInputPorts(S);p++){
        if(ssGetInputPortDataType(S,p)==DYNAMICALLY_TYPED){
            ssSetInputPortDataType(S,p,SS_DOUBLE);
        }
    }
}
#define MDL_SET_INPUT_PORT_COMPLEX_SIGNAL
static void mdlSetInputPortComplexSignal(SimStruct *S,int_T p,CSignal_T cs)
{
    ssSetInputPortComplexSignal(S,p,cs);
}
#define MDL_SET_DEFAULT_PORT_COMPLEX_SIGNALS
static void mdlSetDefaultPortComplexSignals(SimStruct *S)
{
    int_T p;
    for(p=0;p<ssGetNumInputPorts(S);p++){
        if(ssGetInputPortComplexSignal(S,p)==COMPLEX_INHERITED){
            ssSetInputPortComplexSignal(S,p,COMPLEX_NO);
        }
    }
}
static void mdlInitializeSampleTimes(SimStruct *S)
{
    ssSetModelReferenceSampleTimeDisallowInheritance(S);
}
#define MDL_SET_INPUT_PORT_SAMPLE_TIME
static void mdlSetInputPortSampleTime(SimStruct *S,int_T port,real_T period,real_T offset)
{
    if(period<0 || !mxIsFinite(period)){
        ssSetErrorStatus(S,"FastScope: unsupported triggered, asynchronous, or constant port sample time. Use an ordinary continuous/discrete observation point.");return;
    }
    ssSetInputPortSampleTime(S,port,period); ssSetInputPortOffsetTime(S,port,offset);
}
/* Required by some Simulink releases for port-based timing, even for a sink. */
#define MDL_SET_OUTPUT_PORT_SAMPLE_TIME
static void mdlSetOutputPortSampleTime(SimStruct *S,int_T port,real_T period,real_T offset)
{ (void)S;(void)port;(void)period;(void)offset; }
#define MDL_START
static void mdlStart(SimStruct *S)
{
    Capture *c; int_T n=ssGetNumInputPorts(S),p;
    mxArray *args[7],*files=NULL,*trap;
    unsigned short le=1;
    if(sizeof(real_T)!=8 || *((unsigned char*)&le)!=1){
        ssSetErrorStatus(S,"FastScope requires little-endian 64-bit double.");return;
    }
    c=(Capture*)calloc(1,sizeof(*c));
    if(!c){ssSetErrorStatus(S,"FastScope: allocation failed."); return;}
    c->n=n;c->broken=1;
    ssSetPWorkValue(S,0,c);
    c->g=(Group*)calloc((size_t)n,sizeof(Group));
    c->converted=(real_T**)calloc((size_t)n,sizeof(real_T*));
    c->stride=(size_t*)calloc((size_t)n,sizeof(size_t));
    if(!c->g||!c->converted||!c->stride){ssSetErrorStatus(S,"FastScope: allocation failed."); return;}
    for(p=0;p<n;p++){
        DTypeId id=ssGetInputPortDataType(S,p);
        int complexPort=ssGetInputPortComplexSignal(S,p)==COMPLEX_YES;
        size_t width=(size_t)ssGetInputPortWidth(S,p);
        if(complexPort){
            if(id!=SS_DOUBLE&&id!=SS_SINGLE){ssSetErrorStatus(S,"FastScope: complex signals must use double or single.");return;}
            c->converted[p]=(real_T*)calloc(width*2,sizeof(real_T));
        }else if(!supported_type(id)){
            if(!fs_fxp_kind(S,id)){ssSetErrorStatus(S,"FastScope: unsupported fixed-point input.");return;}
            c->stride[p]=(size_t)ssGetDataTypeSize(S,id);
            c->converted[p]=(real_T*)calloc(width,sizeof(real_T));
        }
        if((complexPort||!supported_type(id))&&!c->converted[p]){
            ssSetErrorStatus(S,"FastScope: conversion buffer allocation failed.");return;
        }
    }
    args[0]=mxCreateString(ssGetPath(S));
    args[1]=mxCreateDoubleMatrix(1,(mwSize)n,mxREAL);
    for(p=0;p<n;p++) mxGetPr(args[1])[p]=ssGetInputPortWidth(S,p);
    args[2]=(mxArray*)ssGetSFcnParam(S,NAMES); args[3]=(mxArray*)ssGetSFcnParam(S,LIVE);
    args[4]=mxCreateDoubleMatrix(1,(mwSize)n,mxREAL);
    args[5]=mxCreateDoubleMatrix(1,(mwSize)n,mxREAL);
    args[6]=mxCreateCellMatrix(1,(mwSize)n);
    for(p=0;p<n;p++){
        int_T k,nd=ssGetInputPortNumDimensions(S,p);
        const int_T *dims=ssGetInputPortDimensions(S,p);
        mxArray *shape=mxCreateDoubleMatrix(1,(mwSize)nd,mxREAL);
        if(c->stride[p])mxGetPr(args[4])[p]=(real_T)fs_fxp_kind(S,ssGetInputPortDataType(S,p));
        mxGetPr(args[5])[p]=(ssGetInputPortComplexSignal(S,p)==COMPLEX_YES);
        for(k=0;k<nd;k++)mxGetPr(shape)[k]=(real_T)dims[k];
        mxSetCell(args[6],p,shape);
    }
    trap=mexCallMATLABWithTrap(1,&files,7,args,"fastscope_prepare");
    mxDestroyArray(args[0]); mxDestroyArray(args[1]); mxDestroyArray(args[4]);
    mxDestroyArray(args[5]); mxDestroyArray(args[6]);
    if(trap){
        mxArray *msg=mxGetProperty(trap,0,"message");
        if(msg){char *s=mxArrayToString(msg); if(s){mexPrintf("FastScope: %s\n",s); mxFree(s);}}
        mxDestroyArray(trap);
        ssSetErrorStatus(S,"FastScope: cannot prepare run (see MATLAB Command Window).");return;
    }
    if(!files||!mxIsCell(files)||mxGetNumberOfElements(files)!=(size_t)n+1){
        if(files)mxDestroyArray(files);
        ssSetErrorStatus(S,"FastScope: unexpected file list from fastscope_prepare.");return;
    }
    for(p=0;p<n;p++){
        Group *g=c->g+p;
        g->cols=(size_t)ssGetInputPortWidth(S,p)*(ssGetInputPortComplexSignal(S,p)==COMPLEX_YES?2:1)+1;
        g->capacity=65536/(sizeof(real_T)*g->cols);
        if(!g->capacity) g->capacity=1;
        g->buf=(real_T*)calloc(g->capacity*g->cols,sizeof(real_T));
        g->f=open_path(mxGetCell(files,p),1);
        if(!g->buf||!g->f)break;
    }
    if(p==n){c->done=mxDuplicateArray(mxGetCell(files,n));mexMakeArrayPersistent(c->done);}
    mxDestroyArray(files);
    if(p!=n){ssSetErrorStatus(S,"FastScope: cannot allocate buffer or open recording file.");return;}
    c->broken=0;
}
static void mdlOutputs(SimStruct *S,int_T tid)
{
    int_T p; double now; Capture *c=(Capture*)ssGetPWorkValue(S,0);
    if(!c||c->broken||!ssIsMajorTimeStep(S))return;
    now=wallsec();
    for(p=0;p<c->n;p++){
        Group *g=c->g+p; real_T t; int result;
        int_T ix=ssGetInputPortSampleTimeIndex(S,p);
        if(ssGetInputPortSampleTime(S,p)==CONTINUOUS_SAMPLE_TIME){
            if(!ssIsContinuousTask(S,tid))continue;
        }else if(!ssIsSampleHit(S,ix,tid)) continue;
        t=ssGetTaskTime(S,ix);
        if(!mxIsFinite(t)){c->broken=1;ssSetErrorStatus(S,"FastScope: nonfinite capture time.");return;}
        if(c->converted[p]){
            int ok;
            if(c->stride[p])ok=fs_fxp_values(S,ssGetInputPortDataType(S,p),c->stride[p],
                              ssGetInputPortSignal(S,p),c->converted[p],g->cols-1);
            else ok=fs_cplx_values(ssGetInputPortDataType(S,p),ssGetInputPortSignal(S,p),
                                   c->converted[p],(g->cols-1)/2);
            if(!ok){
                c->broken=1;
                if(!ssGetErrorStatus(S)){ssSetErrorStatus(S,"FastScope: sample conversion failed.");}
                return;
            }
            result=fs_push(g,c->converted[p],SS_DOUBLE,t,now);
        }else result=fs_push(g,ssGetInputPortSignal(S,p),ssGetInputPortDataType(S,p),t,now);
        if(result!=FS_OK){
            c->broken=1;
            if(result==FS_BACKWARD){
                ssSetErrorStatus(S,"FastScope: time moved backward; run incomplete.");
            }else if(result==FS_TYPE){
                ssSetErrorStatus(S,"FastScope: unsupported input type.");
            }else{
                ssSetErrorStatus(S,"FastScope: write/flush failed (disk full?); recording incomplete.");
            }
            return;
        }
    }
}
static void mdlTerminate(SimStruct *S)
{
    Capture *c;int_T p;int writeError=0;
    if(!ssGetPWork(S))return;
    c=(Capture*)ssGetPWorkValue(S,0);if(!c)return;
    if(c->g)for(p=0;p<c->n;p++){
        Group *g=c->g+p;
        if(g->f){if(!c->broken&&!drain(g))writeError=1; if(fclose(g->f))writeError=1;}
        free(g->buf);
    }
    if(c->done&&!c->broken&&!ssGetErrorStatus(S)&&!writeError){
        FILE *f=open_path(c->done,0);
        if(!f)writeError=1;else if(fclose(f))writeError=1;
    }
    if(c->done)mxDestroyArray(c->done);
    if(c->converted){for(p=0;p<c->n;p++)free(c->converted[p]);}
    free(c->converted);free(c->stride);
    free(c->g);free(c);ssSetPWorkValue(S,0,NULL);
    if(writeError){
        ssSetErrorStatus(S,"FastScope: close/flush failed; inspect run files and available disk space.");
    }
}
#ifdef MATLAB_MEX_FILE
#include "simulink.c"
#include "fixedpoint.c"
#else
#error FastScope is a desktop simulation sink; generated code is not supported.
#endif
